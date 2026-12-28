"""Local metadata-only export; explicit operator approval, no model inference."""
import json,pathlib,sys
from agent_catalog_host import refresh,ms
from agent_catalog_refresh import run as catalog, NODE as CATALOG
from agent_model_constellation import run,NODE
if __name__=="__main__":
    if sys.argv[1:]!=["--approved-metadata-refresh"]:raise SystemExit("Explicit metadata refresh approval required")
    snap=refresh(True);now=ms()
    print(json.dumps(run(NODE,{"as_of":now,"catalog":catalog(CATALOG,{"as_of":now,"prior":[],"current":snap}),"additional_catalogs":[],"dispatch":None}),ensure_ascii=False,sort_keys=True,separators=(",",":")))
