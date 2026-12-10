import os
import unittest
from unittest import mock

from app import owner


class TestOwner(unittest.TestCase):

    def test_owner_by_default_username(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(owner.is_owner(1, "MATIN_0893"))
            self.assertTrue(owner.is_owner(1, "@matin_0893"))
            self.assertFalse(owner.is_owner(2, "someone"))
            self.assertFalse(owner.is_owner(2, None))

    def test_explicit_owner_id_wins(self):
        with mock.patch.dict(os.environ, {"MATIN_OWNER_ID": "42", "MATIN_OWNER_USERNAME": ""}, clear=True):
            self.assertTrue(owner.is_owner(42, None))
            self.assertFalse(owner.is_owner(1, "MATIN_0893"))
            self.assertEqual(owner.owner_chat_id(), 42)

    def test_custom_username_env(self):
        with mock.patch.dict(os.environ, {"MATIN_OWNER_USERNAME": "@Boss"}, clear=True):
            self.assertTrue(owner.is_owner(None, "boss"))
            self.assertFalse(owner.is_owner(None, "MATIN_0893"))


if __name__ == "__main__":
    unittest.main()
