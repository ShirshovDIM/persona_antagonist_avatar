import unittest
from unittest.mock import Mock

from avatar.private_service import dispatch_update


class SinglePollRouter(unittest.TestCase):
    def test_chat_surfaces_do_not_share_handler_or_updates(self):
        dm,groups=Mock(),Mock()
        private={"chat":{"type":"private","id":1},"text":"добрый день"}
        group={"chat":{"type":"supergroup","id":-1},"text":"проверка"}
        evt={"chat":{"type":"supergroup","id":-1},"new_chat_member":{"status":"left"}}
        for update in ({"message":private},{"message":group},{"my_chat_member":evt},
                       {"edited_message":group},{"message":{"chat":{"type":"channel"}}}):
            dispatch_update(dm,groups,update)
        dm.handle.assert_called_once_with(private)
        groups.handle.assert_called_once_with(group)
        groups.membership.assert_called_once_with(evt)
