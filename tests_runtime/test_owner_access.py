"""Durable authentication tests; only made-up actors and temporary local state."""
from pathlib import Path
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
import unittest

from avatar.owner_access import OwnerAccess, AccessError


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"owner"/"access.sqlite3"
        self.bot=67890123;self.uid=998877665544
        self.a=OwnerAccess.initialize(self.path,self.bot)

    def test_restart_pending_then_bound_and_no_plain_identity_or_ticket(self):
        code=self.a.invitation()
        b=OwnerAccess.open(self.path,self.bot)
        self.assertEqual(b.invitation(),code)
        self.assertFalse(b.claim(self.uid,"z"*35))
        self.assertTrue(b.claim(self.uid,code))
        c=OwnerAccess.open(self.path,self.bot)
        self.assertTrue(c.is_owner(self.uid));self.assertFalse(c.is_owner(self.uid+1))
        self.assertIsNone(c.invitation());self.assertFalse(c.claim(self.uid+1,code))
        self.assertFalse(c.is_owner(True))
        for value in (str(self.uid),code):
            self.assertNotIn(value.encode(),self.path.read_bytes())
        with self.assertRaises(AccessError):OwnerAccess.open(self.path,self.bot+1)

    def test_revoke_is_fail_closed_and_reissue_requires_explicit_action(self):
        old=self.a.invitation();self.a.claim(self.uid,old);self.a.revoke()
        b=OwnerAccess.initialize(self.path,self.bot)
        self.assertEqual(b.phase(),"locked");self.assertFalse(b.is_owner(self.uid))
        self.assertIsNone(b.invitation())
        new=b.renew();self.assertNotEqual(new,old)
        self.assertFalse(b.claim(self.uid,old));self.assertTrue(b.claim(self.uid,new))
        with self.assertRaises(AccessError):b.renew()

    def test_concurrent_claims_have_one_winner(self):
        code=self.a.invitation()
        def bind(uid):return OwnerAccess.open(self.path,self.bot).claim(uid,code)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(bind,[self.uid,self.uid+1]))
        self.assertEqual(results.count(True),1)

    def test_missing_or_corrupt_state_is_not_reinitialised(self):
        with self.assertRaises(AccessError):OwnerAccess.open(self.path.with_name("absent"),self.bot)
        junk=self.path.with_name("junk");junk.write_bytes(b"not a grant")
        with self.assertRaises(AccessError):OwnerAccess.initialize(junk,self.bot)
        self.assertEqual(junk.read_bytes(),b"not a grant")

    def test_transport_checkpoint_is_idempotent_and_expires(self):
        self.assertTrue(self.a.reserve(122,at=1000))
        self.assertFalse(self.a.reserve(122,at=1001))
        self.assertFalse(self.a.reserve(121,at=1001))
        self.assertEqual(OwnerAccess.open(self.path,self.bot).offset(at=2000),123)
        self.assertEqual(self.a.offset(at=1000+2*86400),0)
        self.assertTrue(self.a.reserve(11,at=1000+2*86400))
