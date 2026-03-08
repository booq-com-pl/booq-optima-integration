import json
import logging
import os
import sys
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import pyodbc
import requests
from dotenv import load_dotenv
from msal import ConfidentialClientApplication
from tabulate import tabulate


def setup_logging() -> None:
    """Configure logging to write to /app/logs/app.log"""
    log_dir = "/app/logs"
    os.makedirs(log_dir, exist_ok=True)

    log_file = os.path.join(log_dir, "app.log")

    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler(sys.stdout)
        ]
    )


def load_env_if_present() -> None:
    if os.path.exists(".env"):
        load_dotenv(".env", override=False)


def env(name: str, default: Optional[str] = None, required: bool = False) -> str:
    val = os.getenv(name, default)
    if required and (val is None or val == ""):
        raise RuntimeError(f"Missing required environment variable: {name}")
    return val if val is not None else ""


def truthy(val: str) -> bool:
    return val.strip().lower() in ("1", "true", "yes", "y", "on")


# ---------------------------
# MSSQL
# ---------------------------

class MSSQLClient:
    def __init__(self) -> None:
        self.driver = env("MSSQL_ODBC_DRIVER", "ODBC Driver 18 for SQL Server")
        self.host = env("MSSQL_HOST", required=True)
        self.port = env("MSSQL_PORT", "1433")
        self.user = env("MSSQL_USER", required=True)
        self.password = env("MSSQL_PASSWORD", required=True)
        self.database = env("MSSQL_DATABASE", "master")
        self.encrypt = env("MSSQL_ENCRYPT", "no")
        self.trust = env("MSSQL_TRUST_SERVER_CERTIFICATE", "yes")
        self.timeout = env("MSSQL_TIMEOUT_SECONDS", "10")

    def conn_str(self) -> str:
        return (
            f"DRIVER={{{self.driver}}};"
            f"SERVER={self.host},{self.port};"
            f"DATABASE={self.database};"
            f"UID={self.user};"
            f"PWD={self.password};"
            f"Encrypt={'yes' if truthy(self.encrypt) else 'no'};"
            f"TrustServerCertificate={'yes' if truthy(self.trust) else 'no'};"
            f"Connection Timeout={self.timeout};"
        )

    def fetch(self, query: str) -> Tuple[List[str], List[List[Any]]]:
        with pyodbc.connect(self.conn_str()) as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                rows = cur.fetchall()
                headers = [d[0] for d in cur.description] if cur.description else []
                data = [list(r) for r in rows]
                return headers, data


# ---------------------------
# SharePoint via Microsoft Graph (app-only)
# ---------------------------

class GraphAuth:
    def __init__(self) -> None:
        self.tenant_id = env("SP_TENANT_ID", required=True)
        self.client_id = env("SP_CLIENT_ID", required=True)
        self.client_secret = env("SP_CLIENT_SECRET", required=True)

        self.authority = f"https://login.microsoftonline.com/{self.tenant_id}"
        self.scope = ["https://graph.microsoft.com/.default"]

        self.app = ConfidentialClientApplication(
            client_id=self.client_id,
            client_credential=self.client_secret,
            authority=self.authority,
        )
        self._token: Optional[str] = None

    def get_token(self) -> str:
        if self._token:
            return self._token

        result = self.app.acquire_token_silent(self.scope, account=None)
        if not result:
            result = self.app.acquire_token_for_client(scopes=self.scope)

        if "access_token" not in result:
            raise RuntimeError(f"Failed to acquire token: {result.get('error')} {result.get('error_description')}")
        self._token = result["access_token"]
        return self._token


class SharePointGraphClient:
    def __init__(self, auth: GraphAuth) -> None:
        self.auth = auth
        self.base = "https://graph.microsoft.com/v1.0"

    def _headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Bearer {self.auth.get_token()}",
            "Content-Type": "application/json",
        }

    def _get(self, url: str, params: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        r = requests.get(url, headers=self._headers(), params=params, timeout=60)
        if not r.ok:
            raise RuntimeError(f"GET {url} failed: {r.status_code} {r.text}")
        return r.json()

    def _post(self, url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        r = requests.post(url, headers=self._headers(), json=payload, timeout=60)
        if not r.ok:
            raise RuntimeError(f"POST {url} failed: {r.status_code} {r.text}")
        return r.json()

    def _delete(self, url: str) -> None:
        r = requests.delete(url, headers=self._headers(), timeout=60)
        if not r.ok:
            raise RuntimeError(f"DELETE {url} failed: {r.status_code} {r.text}")

    def resolve_site_id(self, site_url: str) -> str:
        """
        site_url przykład:
        https://contoso.sharepoint.com/sites/MySite
        """
        # Graph: /sites/{hostname}:{server-relative-path}
        # hostname: contoso.sharepoint.com
        # path: /sites/MySite
        if "://" not in site_url:
            raise RuntimeError("SP_SITE_URL must be a full URL like https://contoso.sharepoint.com/sites/MySite")

        without_scheme = site_url.split("://", 1)[1]
        hostname, path = without_scheme.split("/", 1)
        path = "/" + path

        url = f"{self.base}/sites/{hostname}:{path}"
        data = self._get(url)
        return data["id"]

    def resolve_list_id(self, site_id: str, list_name: str) -> str:
        url = f"{self.base}/sites/{site_id}/lists"
        data = self._get(url)
        for item in data.get("value", []):
            if item.get("displayName") == list_name:
                return item["id"]
        raise RuntimeError(f"List not found on site. displayName={list_name}")

    def create_list_item(self, site_id: str, list_id: str, fields: Dict[str, Any]) -> Dict[str, Any]:
        url = f"{self.base}/sites/{site_id}/lists/{list_id}/items"
        payload = {"fields": fields}
        return self._post(url, payload)

    def list_items_ids(self, site_id: str, list_id: str, top: int = 200) -> List[str]:
        """
        Zwraca ID elementów listy. Uwaga: dla dużych list trzeba obsłużyć paging.
        """
        url = f"{self.base}/sites/{site_id}/lists/{list_id}/items"
        data = self._get(url, params={"$top": str(top), "$select": "id"})
        ids = [v["id"] for v in data.get("value", [])]
        return ids

    def delete_item(self, site_id: str, list_id: str, item_id: str) -> None:
        url = f"{self.base}/sites/{site_id}/lists/{list_id}/items/{item_id}"
        self._delete(url)


# ---------------------------
# Pipelines
# ---------------------------

@dataclass
class Pipeline:
    name: str
    query: str
    sp_site_url: str
    sp_list_name: str
    # mapowanie: nazwa_kolumny_z_SQL -> nazwa_kolumny_wewnetrznej_w_SharePoint
    column_map: Dict[str, str]
    mode: str = "append"  # append albo replace


def load_pipelines() -> List[Pipeline]:
    """
    Szuka pipelines w:
    - pliku wskazanym przez PIPELINES_FILE (domyślnie pipelines.json), jeśli istnieje
    - albo w PIPELINES_JSON (string JSON w env)
    Jeśli nic nie ma, tworzy jedną domyślną pipeline na bazie Twojego zapytania.
    """
    pipelines_file = env("PIPELINES_FILE", "pipelines.json")
    pipelines_json = os.getenv("PIPELINES_JSON")

    raw: Optional[Dict[str, Any]] = None

    if os.path.exists(pipelines_file):
        with open(pipelines_file, "r", encoding="utf-8") as f:
            raw = json.load(f)
    elif pipelines_json:
        raw = json.loads(pipelines_json)

    if raw and "pipelines" in raw:
        pipelines = []
        for p in raw["pipelines"]:
            pipelines.append(
                Pipeline(
                    name=p["name"],
                    query=p["query"],
                    sp_site_url=p["sharepoint"]["site_url"],
                    sp_list_name=p["sharepoint"]["list_name"],
                    column_map=p["sharepoint"]["column_map"],
                    mode=p.get("mode", "append"),
                )
            )
        return pipelines

    # fallback default
    default_site = env("SP_SITE_URL", required=True)
    default_list = env("SP_LIST_NAME", required=True)

    return [
        Pipeline(
            name="default",
            query="SELECT Baz_Nazwa, Baz_Nip, Baz_NazwaBazy FROM [CDN_KNF_Booq_2].[CDN].[Bazy]",
            sp_site_url=default_site,
            sp_list_name=default_list,
            column_map={
                "Baz_Nazwa": "Baz_Nazwa",
                "Baz_Nip": "Baz_Nip",
                "Baz_NazwaBazy": "Baz_NazwaBazy",
            },
            mode=env("SP_MODE", "append"),
        )
    ]


def sql_rows_to_sharepoint_fields(headers: List[str], row: List[Any], column_map: Dict[str, str]) -> Dict[str, Any]:
    # Buduje dict {InternalFieldName: value}
    src = dict(zip(headers, row))
    fields: Dict[str, Any] = {}
    for sql_col, sp_field in column_map.items():
        fields[sp_field] = src.get(sql_col)
    return fields


def run_pipeline(mssql: MSSQLClient, sp: SharePointGraphClient, pipeline: Pipeline) -> None:
    logger = logging.getLogger(__name__)
    headers, data = mssql.fetch(pipeline.query)

    logger.info(f"Pipeline: {pipeline.name}")
    logger.info(f"Data:\n{tabulate(data, headers=headers, tablefmt='github')}")
    logger.info(f"Rows: {len(data)}")

    site_id = sp.resolve_site_id(pipeline.sp_site_url)
    list_id = sp.resolve_list_id(site_id, pipeline.sp_list_name)

    if pipeline.mode.lower() == "replace":
        # Uwaga: to usuwa tylko pierwsze N elementów (top=200). Dla większych list trzeba paging.
        ids = sp.list_items_ids(site_id, list_id, top=200)
        for item_id in ids:
            sp.delete_item(site_id, list_id, item_id)

    created = 0
    for row in data:
        fields = sql_rows_to_sharepoint_fields(headers, row, pipeline.column_map)
        sp.create_list_item(site_id, list_id, fields)
        created += 1

    logger.info(f"SharePoint: created items = {created} (mode={pipeline.mode})")


def main() -> int:
    setup_logging()
    logger = logging.getLogger(__name__)

    load_env_if_present()

    try:
        mssql = MSSQLClient()
        auth = GraphAuth()
        sp = SharePointGraphClient(auth)

        pipelines = load_pipelines()
        for p in pipelines:
            run_pipeline(mssql, sp, p)

        logger.info("Pipeline execution completed successfully")
        return 0
    except Exception as e:
        logger.error(f"ERROR: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())