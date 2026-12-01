"""Until manually stopped: one invited group/topic, one poller, no participant history on disk."""
import hashlib
import hmac
import secrets
import time
from .group_room import GroupRooms
from .owner_access import AccessError


def fingerprint(epoch,*scope):
    return hmac.new(bytes.fromhex(epoch),":".join(str(n) for n in scope).encode("ascii"),hashlib.sha256).hexdigest()


class ShowStore:
    """The existing local protected owner grant holds only a salt and two opaque group tags."""
    def __init__(self,grant):self.grant=grant

    def state(self):
        with self.grant._db() as db:
            r=self.grant._load(db)
            return r.get("show") if r["phase"]=="bound" and not r["paused"] else None

    def arm(self):
        with self.grant._db(True) as db:
            r=self.grant._load(db)
            if r["phase"]!="bound" or r["paused"]:raise AccessError("An active bound owner DM is required. Resume with /start first.")
            if not r.get("show"):
                r["show"]={"epoch":secrets.token_hex(16),"room":"","chat":"","at":0}
                self.grant._save(db,r)

    def end(self):
        with self.grant._db(True) as db:
            r=self.grant._load(db)
            if r.pop("show",None) is not None:self.grant._save(db,r)

    def bind(self,epoch,scope,date):
        with self.grant._db(True) as db:
            r=self.grant._load(db);s=r.get("show")
            if r["phase"]!="bound" or r["paused"] or not s or s["epoch"]!=epoch or s["room"]:return False
            s.update(room=fingerprint(epoch,*scope),chat=fingerprint(epoch,scope[0]),at=date)
            self.grant._save(db,r);return True

    def release(self,epoch,room):
        with self.grant._db(True) as db:
            r=self.grant._load(db);s=r.get("show")
            if s and s["epoch"]==epoch and s["room"]==room:
                s.update(room="",chat="",at=0);self.grant._save(db,r)


class GroupShow:
    def __init__(self,bot,api,grant,me,*,clock=time.monotonic,wall=time.time):
        self.bot,self.grant,self.store=bot,grant,ShowStore(grant)
        self.join=me.get("can_join_groups") is True
        self.uid=None;self.s=None;self.checked=0.;self.clock=clock
        self.rooms=GroupRooms(bot.b,api,bot_id=me["id"],username=me["username"],owner=self._owner,
                              can_join=self.join,clock=clock,wall=wall,capacity=1,
                              enlist=self._enlist,dismiss=self._dismiss)
        bot.end_show=self.end

    def _owner(self):return self.uid

    def sync(self):
        s=self.store.state() if self.join else None
        if (self.s or {}).get("epoch")!=(s or {}).get("epoch"):
            self.rooms.clear();self.uid=None;self.checked=0.
        self.s=s
        self.bot.group_inviter=self.invite if s else None
        return bool(s)

    def end(self):
        self.store.end();self.sync()

    def invite(self,uid):
        if not self.sync() or self.s["room"] or uid!=self.bot.owner or not self.grant.is_owner(uid):
            raise ValueError("No new presentation-room invitation available.")
        self.uid=uid
        return self.rooms.invite(uid)

    def _enlist(self,scope,date):
        if self.s and self.store.bind(self.s["epoch"],scope,date):
            self.checked=self.clock();self.sync();return True
        return False

    def _dismiss(self,scope):
        if self.s:
            self.store.release(self.s["epoch"],fingerprint(self.s["epoch"],*scope));self.sync()

    def membership(self,u):
        if not self.sync():return
        self.rooms.membership(u)
        chat=u.get("chat"); member=u.get("new_chat_member"); date=u.get("date")
        if (self.s["chat"] and isinstance(chat,dict) and type(chat.get("id")) is int and isinstance(member,dict)
            and isinstance(member.get("user"),dict) and member["user"].get("id")==self.rooms.bot_id
            and member.get("status")!="member" and type(date) is int and date>=self.s["at"]
            and fingerprint(self.s["epoch"],chat["id"])==self.s["chat"]):
            self.store.release(self.s["epoch"],self.s["room"]);self.rooms.clear();self.sync()

    def handle(self,msg):
        if not self.sync():return
        identified=self.rooms._identity(msg)
        if not identified:return
        scope,_,mid,date=identified
        if self.s["room"]:
            if fingerprint(self.s["epoch"],*scope)!=self.s["room"] or date<self.s["at"]:return
            text=msg.get("text")
            if not isinstance(text,str):return
            if self.rooms._reply_id(msg,scope) is None:
                head=text.split(maxsplit=1)[0].lower() if text.strip() else ""
                if head not in {"/"+n+"@"+self.rooms.username for n in ("ask","say","circle","groupoff")}:return
            if self.uid is None or self.clock()-self.checked>=600:
                uid=self.rooms.verified_admin(scope[0],self.grant.is_owner)
                if type(uid) is not int or uid<=0:
                    self.rooms.clear();self.uid=None;return
                self.uid=uid;self.checked=self.clock()
                self.rooms.restore(scope,uid,self.s["at"],mid)
        self.rooms.handle(msg)
