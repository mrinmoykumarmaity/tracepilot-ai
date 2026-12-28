import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from dotenv import dotenv_values
from . import router
from . import __main__ as setup

CONFIG = {"AI_ENABLED":"true","AI_PROVIDER":"ollama","GROQ_ENABLED":"true",
          "GROQ_API_KEY":"local-test-placeholder","AI_TIMEOUT_SECONDS":"1"}
SAMPLE = router.Source.BUILTIN_SAMPLE
FACTS = router.Facts("rate_limit", 200, 150)
REAL_CLIENT = httpx.AsyncClient


class Routing(unittest.TestCase):
    def setUp(self):
        self.called = []
        self.options = []
        self.config = CONFIG.copy()
        self.codes = {}
        self.bad = False
        self.timeout = False

    def response(self, req):
        host = req.url.host
        self.called.append(host)
        data = json.loads(req.content)
        obj = {"classification":"healthy" if self.bad else "rate_limit",
               "explanation":"A rate limit was observed."}
        if self.timeout:
            raise httpx.ReadTimeout("no response")
        if host == "api.groq.com":
            self.assertEqual(req.headers["authorization"], "Bearer local-test-placeholder")
            self.assertTrue(data["response_format"]["json_schema"]["strict"])
            response = {"choices":[{"message":{"content":json.dumps(obj)}}]}
        else:
            self.assertEqual(host, "localhost")
            self.assertNotIn("authorization", req.headers)
            self.assertFalse(data["stream"])
            response = {"message":{"content":json.dumps(obj)}}
        return httpx.Response(self.codes.get(host, 200), json=response)

    def check(self, mode, **kwargs):
        def new_client(**options):
            self.options.append(options)
            return REAL_CLIENT(transport=httpx.MockTransport(self.response), **options)
        with patch.object(router,"settings",return_value=self.config), \
             patch.object(router.httpx,"AsyncClient",side_effect=new_client):
            return asyncio.run(router.analyse(FACTS, mode=mode, **kwargs))

    def test_compare(self):
        result = self.check("compare", source=SAMPLE)
        self.assertEqual(result["mode"], "compare")
        self.assertCountEqual(self.called, ["localhost","api.groq.com"])
        self.assertNotIn(CONFIG["GROQ_API_KEY"], json.dumps(result))
        self.assertFalse(self.options[0]["trust_env"])
        self.assertFalse(self.options[0]["follow_redirects"])

    def test_private_never_cloud(self):
        for mode in ("groq","compare","auto",None):
            result = self.check(mode)
            self.assertEqual(result["mode"], "ollama")
        self.assertEqual(self.called, ["localhost"] * 4)

    def test_unsafe_browser_flag_ignored(self):
        self.check("compare", source="builtin_sample")
        self.assertEqual(self.called, ["localhost"])

    def test_failed_cloud_fallback(self):
        self.codes["api.groq.com"] = 429
        result=self.check("auto", source=SAMPLE)
        self.assertEqual(result["mode"], "ollama")
        self.assertEqual(self.called, ["api.groq.com","localhost"])

    def test_failed_private_stays_private(self):
        self.codes["localhost"] = 500
        self.assertEqual(self.check("auto")["mode"], "rules_only")
        self.assertEqual(self.called, ["localhost"])

    def test_no_key(self):
        self.config["GROQ_API_KEY"] = ""
        self.assertEqual(self.check("compare",source=SAMPLE)["mode"], "ollama")
        self.assertEqual(self.called, ["localhost"])

    def test_disabled(self):
        self.config["AI_ENABLED"] = "false"
        self.assertEqual(self.check("compare",source=SAMPLE)["mode"], "rules_only")
        self.assertFalse(self.called)

    def test_bad_result_rejected(self):
        self.bad=True
        res=self.check("compare",source=SAMPLE)
        self.assertEqual(res["mode"], "rules_only")
        self.assertEqual(res["classification"], "rate_limit")

    def test_timeout(self):
        self.timeout=True
        self.assertEqual(self.check("ollama")["results"][0]["error"],"timeout")

    def test_local_address_enforced(self):
        self.config["OLLAMA_BASE_URL"]="https://other.example"
        self.assertEqual(self.check("ollama")["mode"], "rules_only")
        self.assertFalse(self.called)

    def test_labels_and_counts(self):
        with self.assertRaises(ValueError):
            router.Facts("my private text", 200, 150)
        with self.assertRaises(ValueError):
            router.Facts("auth_rejected", 20, 35)

    def test_deadline(self):
        self.assertEqual(self.check("auto",source=SAMPLE,budget_seconds=0)["mode"],"rules_only")
        self.assertFalse(self.called)


class Setup(unittest.TestCase):
    def test_setup_and_preservation(self):
        with tempfile.TemporaryDirectory() as d, patch.object(setup, "ROOT", Path(d)):
            setup.prepare(CONFIG["GROQ_API_KEY"])
            f=Path(d)/".env"
            first=dotenv_values(f)
            self.assertEqual(len(first["JWT_SECRET"]),64)
            f.write_text(f.read_text().replace("sqlite:///./data/tracepilot.db","sqlite:///./abc.db"))
            setup.prepare()
            second=dotenv_values(f)
            self.assertEqual(second["JWT_SECRET"],first["JWT_SECRET"])
            self.assertEqual(second["GROQ_API_KEY"],CONFIG["GROQ_API_KEY"])
            self.assertEqual(second["DATABASE_URL"],"sqlite:///./abc.db")
            self.assertIn(".env",(Path(d)/".gitignore").read_text().splitlines())

    def test_invalid_key(self):
        with tempfile.TemporaryDirectory() as d, patch.object(setup, "ROOT", Path(d)):
            with self.assertRaises(ValueError):
                setup.prepare("test\nINJECTED=1")
            self.assertFalse((Path(d)/".env").exists())
