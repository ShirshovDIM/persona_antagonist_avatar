"""One bot-scoped local access grant. No human ID, username, message, or transcript on disk."""
import base64
from contextlib import contextmanager
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time


class AccessError(RuntimeError): pass


def _protect(raw, *, read=False):
    if os.name!="nt":return raw  # 0700 directory and 0600 database belong to the operator
    try:
        import win32crypt
        if read:return win32crypt.CryptUnprotectData(raw,None,None,None,1)[1]
        return win32crypt.CryptProtectData(raw,"Antagonist local access",None,None,None,1)
    except Exception:
        raise AccessError("Cannot open local access with this Windows account (pywin32/DPAPI required).") from None


def _verify_directory(p):
    if not p.is_dir() or p.is_symlink() or getattr(p,"is_junction",lambda:False)():
        raise AccessError("Use a private operator directory, not a link.")
    if os.name!="nt":
        if p.stat().st_uid!=os.getuid() or p.stat().st_mode & 0o077:raise AccessError("Owner directory is not private.")
        return
    try:
        import win32api, win32con, win32security as ws
        me=ws.GetTokenInformation(ws.OpenProcessToken(win32api.GetCurrentProcess(),win32con.TOKEN_QUERY),ws.TokenUser)[0]
        allowed={str(me),str(ws.CreateWellKnownSid(ws.WinLocalSystemSid,None))}
        sd=ws.GetNamedSecurityInfo(str(p),ws.SE_FILE_OBJECT,ws.DACL_SECURITY_INFORMATION|ws.OWNER_SECURITY_INFORMATION)
        if str(sd.GetSecurityDescriptorOwner()) not in allowed|{str(ws.CreateWellKnownSid(ws.WinBuiltinAdministratorsSid,None))}:
            raise ValueError()
        acl=sd.GetSecurityDescriptorDacl()
        if acl is None or not acl.GetAceCount():raise ValueError()
        for i in range(acl.GetAceCount()):
            header,mask,sid=acl.GetAce(i)
            if header[0]!=ws.ACCESS_ALLOWED_ACE_TYPE or str(sid) not in allowed:raise ValueError()
    except Exception:raise AccessError("Windows owner directory permissions are not private.") from None


def _private_directory(p):
    if p.is_symlink() or getattr(p,"is_junction",lambda:False)():raise AccessError("Use a private operator directory, not a link.")
    try:p.mkdir(mode=0o700,parents=True,exist_ok=False)
    except FileExistsError:
        _verify_directory(p)
        return
    if os.name=="nt":
        try:
            import ntsecuritycon, win32api, win32con, win32security as ws
            me=ws.GetTokenInformation(ws.OpenProcessToken(win32api.GetCurrentProcess(),win32con.TOKEN_QUERY),ws.TokenUser)[0]
            acl=ws.ACL()
            for sid in (me,ws.CreateWellKnownSid(ws.WinLocalSystemSid,None)):
                acl.AddAccessAllowedAceEx(ws.ACL_REVISION,3,ntsecuritycon.FILE_ALL_ACCESS,sid)
            ws.SetNamedSecurityInfo(str(p),ws.SE_FILE_OBJECT,ws.DACL_SECURITY_INFORMATION|ws.PROTECTED_DACL_SECURITY_INFORMATION,
                                    None,None,acl,None)
        except Exception:raise AccessError("Could not create a private Windows ACL for local access.") from None


def _positive(value):return type(value) is int and 0<value<2**63


class OwnerAccess:
    def __init__(self,path,bot):
        if not _positive(bot):raise AccessError("Invalid bot for owner access.")
        self.path=Path(path).absolute();self.bot=bot

    @contextmanager
    def _db(self,write=False):
        conn=None
        try:
            if self.path.is_symlink() or not self.path.is_file():raise AccessError("Owner grant is missing.")
            if os.name!="nt" and (self.path.stat().st_mode&0o077 or self.path.stat().st_uid!=os.getuid()):
                raise AccessError("Owner file must be private.")
            conn=sqlite3.connect(self.path.as_uri()+"?mode=rw",uri=True,timeout=5,isolation_level=None)
            conn.execute("PRAGMA trusted_schema=OFF")
            if write:
                conn.execute("PRAGMA secure_delete=ON")
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            if write:conn.commit()
        except (sqlite3.Error,OSError,ValueError,KeyError,TypeError,IndexError):
            raise AccessError("Owner state could not be verified; private access stays closed.") from None
        finally:
            if conn is not None:conn.close()  # rollback any uncommitted write

    @classmethod
    def initialize(cls,path,bot):
        """Explicit operator provisioning only. Never repair, replace, or re-enrol an existing grant."""
        self=cls(path,bot);_private_directory(self.path.parent)
        try:fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:return cls.open(path,bot)
        os.close(fd)
        with self._db(True) as db:
            db.execute("CREATE TABLE access(slot INTEGER PRIMARY KEY CHECK(slot=1), sealed BLOB NOT NULL)")
            db.execute("CREATE TABLE transport(slot INTEGER PRIMARY KEY CHECK(slot=1), next INTEGER, touched INTEGER)")
            db.execute("INSERT INTO transport VALUES(1,0,0)")
            self._save(db,self._fresh("pending"))
        return self

    @classmethod
    def open(cls,path,bot):
        self=cls(path,bot);_verify_directory(self.path.parent);self.phase();return self

    def _fresh(self,phase):
        return {"v":1,"bot":self.bot,"phase":phase,"key":secrets.token_hex(32),"tag":"","notice":False,"paused":False}

    @staticmethod
    def _save(db,r):
        data=_protect(json.dumps(r,separators=(",",":")).encode())
        db.execute("INSERT OR REPLACE INTO access VALUES(1,?)",(data,))

    def _load(self,db):
        row=db.execute("SELECT sealed FROM access WHERE slot=1 AND length(sealed) BETWEEN 1 AND 8192").fetchone()
        if row is None:raise AccessError("Missing owner grant.")
        r=json.loads(_protect(row[0],read=True))
        if (not isinstance(r,dict) or r.get("v")!=1 or r.get("bot")!=self.bot
                or r.get("phase") not in {"pending","bound","locked"} or not re.fullmatch("[a-f0-9]{64}",r["key"])
                or not re.fullmatch("[a-f0-9]{64}" if r["phase"]=="bound" else "",r["tag"])
                or type(r["notice"]) is not bool or type(r["paused"]) is not bool):
            raise AccessError("Invalid grant or different bot. No account will be admitted.")
        return r

    def _value(self):
        with self._db() as db:return self._load(db)

    @staticmethod
    def _mac(r,label):
        return hmac.digest(bytes.fromhex(r["key"]),f"fb-owner-v1:{r['bot']}:{label}".encode("ascii"),"sha256")

    def _ticket(self,r):
        if r["phase"]!="pending":return None
        return base64.urlsafe_b64encode(self._mac(r,"enrol")).rstrip(b"=").decode("ascii")

    def _matches(self,r,uid):
        return r["phase"]=="bound" and _positive(uid) and hmac.compare_digest(r["tag"],self._mac(r,f"uid:{uid}").hex())

    def phase(self):return self._value()["phase"]
    def invitation(self):return self._ticket(self._value())
    def is_owner(self,uid):return self._matches(self._value(),uid)

    def flags(self,uid):
        r=self._value()
        return (r["notice"],r["paused"]) if self._matches(r,uid) else None

    def claim(self,uid,code):
        if not _positive(uid) or not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",code):return False
        with self._db(True) as db:
            old=self._load(db);expected=self._ticket(old)
            if expected is None or not hmac.compare_digest(expected,code):return False
            # Rotate the secret, not just a flag: even the local bootstrap link disappears.
            r=self._fresh("bound");r["tag"]=self._mac(r,f"uid:{uid}").hex()
            self._save(db,r)
            return True

    def flag(self,uid,name,value):
        if name not in {"notice","paused"} or type(value) is not bool:raise AccessError("Invalid access setting.")
        with self._db(True) as db:
            r=self._load(db)
            if not self._matches(r,uid):raise AccessError("No grant for this account.")
            r[name]=value;self._save(db,r)

    def revoke(self):
        with self._db(True) as db:
            self._load(db);self._save(db,self._fresh("locked"))

    def renew(self):
        with self._db(True) as db:
            if self._load(db)["phase"]=="bound":raise AccessError("Revoke the existing owner explicitly first.")
            r=self._fresh("pending");self._save(db,r);return self._ticket(r)

    # Bot-wide transport cursor, not a person's message_id. A crash after reservation
    # may drop one reply but never resends a paid response or ambiguous Telegram upload.
    _CURSOR_TTL=36*3600
    def offset(self,at=None):
        now=int(time.time() if at is None else at)
        with self._db() as db:
            off,stamp=db.execute("SELECT next,touched FROM transport WHERE slot=1").fetchone()
            return off if now-stamp<self._CURSOR_TTL else 0

    def reserve(self,update_id,at=None):
        if type(update_id) is not int or not 0<=update_id<2**63-1:return False
        now=int(time.time() if at is None else at)
        with self._db(True) as db:
            off,stamp=db.execute("SELECT next,touched FROM transport WHERE slot=1").fetchone()
            if now-stamp<self._CURSOR_TTL and update_id<off:return False
            db.execute("UPDATE transport SET next=?,touched=? WHERE slot=1",(update_id+1,now))
            return True
