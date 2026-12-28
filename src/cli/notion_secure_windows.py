"""Single-data-source Notion credential enrollment and transport on Windows.

No plaintext token files. Enrollment prompts once, with echo disabled. Notion's
ordinary read/post authorization and the exact post approval hash are unchanged.
"""
import argparse
import ctypes
from ctypes import wintypes
import getpass
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import warnings
import uuid

try:
    from . import notion_chat_transport as transport
except ImportError:
    import notion_chat_transport as transport

CLI = Path(__file__).resolve().with_name("notion_chat_transport.py")
REPO = CLI.parents[2]
TOKEN_PATTERN = re.compile(rb"[A-Za-z0-9_\-.]{1,512}")
MAX_BLOB = 64 * 1024
CRYPTPROTECT_UI_FORBIDDEN = 0x1
SAFE_ENV = ("SystemRoot", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA")


class SecureError(Exception):
    pass


def require(ok, message):
    if not ok:
        raise SecureError(message)


def zero(value):
    if isinstance(value, bytearray):
        value[:] = b"\0" * len(value)


def source_uuid(value):
    try:
        return transport.identifier(value)
    except transport.TransportError:
        raise SecureError("Exact approved Notion data-source UUID required") from None


class Blob(ctypes.Structure):
    _fields_ = (("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte)))


class WindowsDPAPI:
    """OS current-user protection; never use LocalMachine scope."""
    def __init__(self):
        require(os.name == "nt" and hasattr(ctypes, "WinDLL"), "Windows current-user DPAPI required")
        crypt = ctypes.WinDLL("crypt32.dll",use_last_error=True)
        kernel = ctypes.WinDLL("kernel32.dll",use_last_error=True)
        self.protect_fn=crypt.CryptProtectData
        self.protect_fn.argtypes=[ctypes.POINTER(Blob),wintypes.LPCWSTR,ctypes.POINTER(Blob),
                                  ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
        self.protect_fn.restype=wintypes.BOOL
        self.unprotect_fn=crypt.CryptUnprotectData
        self.unprotect_fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.POINTER(Blob),
                                    ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
        self.unprotect_fn.restype=wintypes.BOOL
        self.free=kernel.LocalFree
        self.free.argtypes=[ctypes.c_void_p]
        self.free.restype=ctypes.c_void_p

    def _apply(self, protect, data, source):
        entropy=bytearray(("NOL-EATER/notion-dpapi/v1/"+source).encode("ascii"))
        input_buf=(ctypes.c_ubyte*len(data)).from_buffer(data)
        entropy_buf=(ctypes.c_ubyte*len(entropy)).from_buffer(entropy)
        incoming=Blob(len(data),input_buf)
        extra=Blob(len(entropy),entropy_buf)
        result=Blob()
        try:
            fn=self.protect_fn if protect else self.unprotect_fn
            description="NOL-EATER Notion source" if protect else None
            ok=fn(ctypes.byref(incoming),description,ctypes.byref(extra),None,None,
                  CRYPTPROTECT_UI_FORBIDDEN,ctypes.byref(result))
            require(bool(ok) and bool(result.pbData) and 0<result.cbData<=MAX_BLOB,
                    "Windows current-user DPAPI failed")
            out=bytearray(result.cbData)
            ctypes.memmove((ctypes.c_ubyte*len(out)).from_buffer(out),result.pbData,len(out))
            return out
        finally:
            if result.pbData:
                if result.cbData <= MAX_BLOB:
                    ctypes.memset(result.pbData,0,result.cbData)
                self.free(ctypes.cast(result.pbData,ctypes.c_void_p))
            zero(entropy)

    def protect(self, plaintext, source):
        return self._apply(True,plaintext,source)

    def unprotect(self, ciphertext, source):
        return self._apply(False,ciphertext,source)


def known_local_appdata():
    """Ask Windows for the actual per-user folder, not an overrideable path."""
    require(os.name=="nt","Windows current-user DPAPI required")
    shell=ctypes.WinDLL("shell32.dll",use_last_error=True)
    ole=ctypes.WinDLL("ole32.dll",use_last_error=True)
    get=shell.SHGetKnownFolderPath
    get.argtypes=[ctypes.c_void_p,wintypes.DWORD,wintypes.HANDLE,ctypes.POINTER(ctypes.c_void_p)]
    get.restype=ctypes.c_long
    release=ole.CoTaskMemFree
    release.argtypes=[ctypes.c_void_p]
    release.restype=None
    guid=(ctypes.c_ubyte*16).from_buffer_copy(uuid.UUID("F1B32785-6FBA-4FCF-9D55-7B8E7F157091").bytes_le)
    result=ctypes.c_void_p()
    try:
        code=get(ctypes.byref(guid),0,None,ctypes.byref(result))
        require(code==0 and bool(result.value),"Windows per-user LocalAppData path unavailable")
        return Path(ctypes.wstring_at(result.value))
    finally:
        if result.value: release(result)


def safe_node(path, expected_dir=None):
    """Reject symbolic links and junction/reparse nodes; inspect no file contents."""
    try:
        state=path.lstat()
    except FileNotFoundError:
        return False
    require(not stat.S_ISLNK(state.st_mode) and
            not getattr(state,"st_file_attributes",0)&getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400),
            "Credential storage cannot be a link or reparse point")
    if expected_dir is not None:
        require((stat.S_ISDIR(state.st_mode) if expected_dir else stat.S_ISREG(state.st_mode)),
                "Unexpected credential-storage object type")
    return True


class Store:
    def __init__(self, local_dir, source):
        self.source=source_uuid(source)
        local=Path(local_dir)
        require(local.is_absolute() and safe_node(local,True),"Verified per-user local AppData directory required")
        self.directory=local/"NOL-EATER"/"notion-secrets"
        resolved=self.directory.resolve()
        require(resolved!=REPO and REPO not in resolved.parents and
                resolved.is_relative_to(local.resolve()),"Credential directory must be outside repository")
        self.path=self.directory/(self.source+".dpapi")
        self.journal=self.directory/(self.source+".sqlite")
        self.quarantine=self.directory/(self.source+".quarantine.sqlite")

    def check_dirs(self, create=False):
        for directory in (self.directory.parent,self.directory):
            if not safe_node(directory,True):
                if not create: return False
                try: directory.mkdir(mode=0o700)
                except FileExistsError: pass
                require(safe_node(directory,True),"Could not establish credential directory")
        return True

    def present(self):
        return self.check_dirs() and safe_node(self.path,False)

    def save(self, ciphertext):
        require(isinstance(ciphertext,bytearray) and 0<len(ciphertext)<=MAX_BLOB,"Invalid encrypted credential envelope")
        self.check_dirs(create=True)
        require(not safe_node(self.path,False),"Credential already enrolled; not overwritten")
        # Exclusive create. On error, leave uncertain file for manual inspection;
        # never delete an existing credential or write plaintext to disk.
        with self.path.open("xb") as stream:
            stream.write(ciphertext)
            stream.flush()
            os.fsync(stream.fileno())

    def load(self):
        require(self.present(),"No credential enrolled for exact source")
        with self.path.open("rb") as stream:
            raw=bytearray(stream.read(MAX_BLOB+1))
        require(0<len(raw)<=MAX_BLOB,"Invalid encrypted envelope")
        return raw

    def journal_for_post(self):
        self.check_dirs()
        safe_node(self.journal,False)
        return self.journal


def masked_token():
    require(sys.stdin.isatty() and sys.stdin is sys.__stdin__,"Open an interactive Windows console; no piped credential input")
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        value=getpass.getpass("Notion connection token (hidden): ")
    try:
        try: result=bytearray(value.encode("ascii"))
        except UnicodeError: raise SecureError("Invalid Notion token format") from None
    finally:
        del value
    if not TOKEN_PATTERN.fullmatch(result):
        zero(result)
        raise SecureError("Invalid Notion token format")
    return result


def enroll(store, dpapi, *, prompt=masked_token):
    require(not store.present(),"Credential already enrolled; not overwritten")
    plaintext=prompt()
    ciphertext=None
    try:
        require(isinstance(plaintext,bytearray) and TOKEN_PATTERN.fullmatch(plaintext),
                "Invalid Notion token format")
        ciphertext=dpapi.protect(plaintext,store.source)
        store.save(ciphertext)
    finally:
        zero(plaintext)
        zero(ciphertext)


def status(store):
    return {"source_scope":"exact_operator_selected_uuid","credential_encrypted_file_present":bool(store.present()),
            "windows_dpapi_required":True,"credential_decrypted":False,
            "live_permissions_verified":False,"external_actions":0,"extra_llm_calls":0,
            "note":"Encrypted file presence does not establish a valid token or Notion access."}


def command(store, request, approval, acknowledge=()):
    require(isinstance(request,dict) and request.get("op") in ("preflight","poll","status","post"),
            "Invalid Notion operation")
    op=request["op"]
    require(isinstance(acknowledge,(list,tuple)) and all(isinstance(h,str) and re.fullmatch(r"[0-9a-f]{64}",h) for h in acknowledge), "Invalid quarantine acknowledgement hash")
    require(not acknowledge or op in ("poll","status"), "Quarantine acknowledgement requires poll or status")
    require(approval is None or (op=="post" and re.fullmatch(r"[0-9a-f]{64}",approval)),
            "Post approval must bind the exact preview SHA-256")
    # Isolated mode excludes script directory from sys.path; the fixed bootstrap
    # below restores ONLY the trusted script directory for sibling imports.
    bootstrap="import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); sys.argv.pop(0); runpy.run_path(sys.argv[0],run_name='__main__')"
    argv=[sys.executable,"-I","-B","-X","utf8","-c",bootstrap,str(CLI.parent),str(CLI),"--source",store.source]
    needs_token=op in ("poll","status") or (op=="post" and approval is not None)
    if op!="preflight":
        transport.source_input(request,store.source)
    if approval is not None:
        # Recompute the same preview fingerprint before decrypting.
        expected=transport.Adapter(store.source,[store.source],None).run(request)["dedup_sha256"]
        require(approval==expected,"Post approval does not match the preview")
        argv+=["--approve-sha256",approval,"--journal",str(store.journal_for_post())]
    if op in ("poll","status"):
        require(store.present(),"No credential enrolled for exact source")
        safe_node(store.quarantine,False)
        argv+=["--quarantine-ledger",str(store.quarantine)]
        for fingerprint in acknowledge: argv+=["--ack-quarantine-sha256",fingerprint]
    return argv,needs_token


def invoke(store, dpapi, request, approval=None, *, acknowledge=(), runner=subprocess.run, environ=None):
    argv,needs_token=command(store,request,approval,acknowledge)
    source_env=os.environ if environ is None else environ
    # Limited Windows runtime variables: never inherit API keys, proxy or Python path.
    env={key:source_env[key] for key in SAFE_ENV if key in source_env}
    env["NOL_NOTION_ALLOWED_SOURCES"]=store.source
    env["PYTHONIOENCODING"]="utf-8"
    plaintext=None
    ciphertext=None
    token=None
    try:
        if needs_token:
            ciphertext=store.load()
            plaintext=dpapi.unprotect(ciphertext,store.source)
            require(isinstance(plaintext,bytearray) and TOKEN_PATTERN.fullmatch(plaintext),"Invalid decrypted credential")
            token=plaintext.decode("ascii")
            env["NOL_NOTION_TOKEN"]=token
        if request["op"]=="preflight":
            # Credential presence without decryption or fake token injection.
            result=transport.connection_preflight(store.source,[store.source],store.present(),request)
            return 0,json.dumps(result,ensure_ascii=False).encode("utf-8"),b""
        raw=json.dumps(request,ensure_ascii=False).encode("utf-8")
        require(len(raw)<=transport.MAX_INPUT,"Input exceeded Notion adapter size limit")
        child=runner(argv,input=raw,env=env,capture_output=True,check=False,timeout=600)
        out,err=child.stdout,child.stderr
        require(isinstance(out,bytes) and isinstance(err,bytes),"Unexpected adapter output")
        if token and (token.encode("ascii") in out or token.encode("ascii") in err):
            raise SecureError("Adapter output withheld: credential-like content detected")
        return child.returncode,out,err
    finally:
        env.pop("NOL_NOTION_TOKEN",None)
        token=None
        zero(plaintext)
        zero(ciphertext)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("setup","status","dry-run","run"))
    parser.add_argument("--source",required=True,help="Exact approved data-source UUID")
    parser.add_argument("--approve-sha256",help="Explicit exact-post approval, never a credential")
    parser.add_argument("--ack-quarantine-sha256",action="append",default=[],help="Acknowledge exact quarantine revision locally; never posts to Notion")
    args=parser.parse_args()
    try:
        require(os.name=="nt","Windows current-user DPAPI required; unsupported platform")
        require(args.action=="run" or args.approve_sha256 is None and not args.ack_quarantine_sha256,"Approval and acknowledgement flags belong only to run")
        store=Store(known_local_appdata(),args.source)
        if args.action=="setup":
            enroll(store,WindowsDPAPI())
            print('{"state":"encrypted_credential_enrolled","live_permissions_verified":false}')
            return 0
        if args.action in ("status","dry-run"):
            print(json.dumps(status(store)))
            return 0
        raw=sys.stdin.buffer.read(transport.MAX_INPUT+1)
        require(len(raw)<=transport.MAX_INPUT,"Input exceeded Notion adapter size limit")
        request=json.loads(raw)
        code,out,err=invoke(store,WindowsDPAPI(),request,args.approve_sha256,acknowledge=args.ack_quarantine_sha256)
        sys.stdout.buffer.write(out)
        sys.stderr.buffer.write(err)
        return code
    except SecureError as exc:
        print(str(exc),file=sys.stderr)
    except (Exception,KeyboardInterrupt):
        # Never print exception repr or subprocess arguments/output here.
        print("Credential setup or Notion execution failed safely; no plaintext output",file=sys.stderr)
    return 2


if __name__=="__main__":
    sys.exit(main())
