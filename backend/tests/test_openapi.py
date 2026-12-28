"""核对真实路由、输入输出 Schema、鉴权、离线资源与命令行导出。"""
import json
from pathlib import Path
import re
import unittest
from http import HTTPStatus
from importlib.util import find_spec
from secrets import token_hex

from werkzeug.security import generate_password_hash

from app import create_app, db
from app.models import User
from tests.isolated_app import isolated_app

DOCS = "/api/docs"
SPEC = "/api/openapi.json"
PUBLIC = {("get", "/api/health"), ("post", "/api/auth/login"), ("post", "/api/auth/register")}
CREATED = {"register", "create_task", "add_task_sources", "create_document", "create_preference"}
VALIDATOR = find_spec("openapi_spec_validator") is not None


def operations(spec):
    for path, group in spec["paths"].items():
        for method, operation in group.items():
            if method != "parameters":
                yield (method, path), operation


class OpenApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://",
                              "JWT_SECRET_KEY": token_hex(32)})
        cls.addClassCleanup(cls.app.extensions["embedding_pool"].shutdown)
        cls.client = cls.app.test_client()
        cls.spec = cls.client.get(SPEC).get_json()

    @unittest.skipUnless(VALIDATOR, "安装 requirements-test.txt 启用规范验证")
    def test_openapi_standard(self):
        from openapi_spec_validator import validate
        validate(self.spec)

    def test_published_spec_matches_running_app(self):
        path = Path(__file__).resolve().parents[2] / "docs" / "openapi.json"
        self.assertEqual(json.loads(path.read_bytes()), self.spec,
                         "请重新导出 docs/openapi.json，保证离线接口说明与应用一致")

    def test_routes_methods_and_responses(self):
        actual = set()
        for rule in self.app.url_map.iter_rules():
            if not rule.rule.startswith("/api/") or rule.rule.startswith(DOCS) or rule.rule == SPEC:
                continue
            path = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", r"{\1}", rule.rule)
            for method in rule.methods - {"OPTIONS", "HEAD"}:
                actual.add((method.lower(), path))
        documented = dict(operations(self.spec))
        self.assertEqual(set(documented), actual)
        self.assertEqual(len(actual), 26)
        self.assertEqual(len({op["operationId"] for op in documented.values()}), len(actual))
        for (method, path), op in documented.items():
            with self.subTest(method=method, path=path):
                self.assertRegex(op["summary"], r"[\u4e00-\u9fff]")
                self.assertNotIn("422", op["responses"])
                status = "201" if op["operationId"] in CREATED else "200"
                schema = op["responses"][status]["content"]["application/json"]["schema"]
                keys = {"code", "message", "data"}
                if path == "/api/health":
                    keys.add("status")
                self.assertEqual(set(schema["required"]), keys)
                self.assertIn("$ref", schema["properties"]["data"])
                for code, response in op["responses"].items():
                    if int(code) >= 400:
                        name = HTTPStatus(int(code)).name
                        self.assertEqual(response["$ref"], "#/components/responses/" + name)
                        media = self.spec["components"]["responses"][name]["content"]["application/json"]
                        self.assertEqual(media["example"]["code"], int(code))
                        self.assertIsNone(media["example"]["data"])

    def test_security_matches_unauthenticated_requests(self):
        scheme = self.spec["components"]["securitySchemes"]["bearerAuth"]
        self.assertEqual((scheme["type"], scheme["scheme"], scheme["bearerFormat"]), ("http", "bearer", "JWT"))
        for key, op in operations(self.spec):
            if key in PUBLIC:
                self.assertEqual(op["security"], [])
                continue
            self.assertEqual(op["security"], [{"bearerAuth": []}])
            self.assertIn("401", op["responses"])
            method, path = key
            response = self.client.open(re.sub(r"\{[^}]+\}", "1", path), method=method.upper())
            self.assertEqual((response.status_code, response.json["code"]), (401, 401), key)

    def test_input_constraints_and_examples(self):
        paths = self.spec["paths"]
        schemas = self.spec["components"]["schemas"]
        bodies = queries = 0
        for (method, path), op in operations(self.spec):
            if "requestBody" in op:
                bodies += 1
                self.assertTrue(op["requestBody"]["required"])
                media = op["requestBody"]["content"]["application/json"]
                schema = schemas[media["schema"]["$ref"].split("/")[-1]]
                self.assertFalse(schema["additionalProperties"])
                self.assertTrue(set(schema.get("required", ())) <= media["example"].keys())
                self.assertTrue(media["example"].keys() <= schema["properties"].keys())
                self.assertIn("400", op["responses"])
            if op.get("parameters"):
                queries += 1
                params = {p["name"]: p["schema"] for p in op["parameters"]}
                self.assertEqual(params["page"]["default"], 1)
                self.assertEqual(params["page_size"]["maximum"], 100)
                self.assertIn("400", op["responses"])
        self.assertEqual((bodies, queries), (12, 4))
        password = schemas["RegisterInput"]["properties"]["password"]
        self.assertEqual((password["minLength"], password["maxLength"], password["writeOnly"]), (8, 128, True))
        self.assertEqual(schemas["SemanticQuery"]["properties"]["top_k"]["maximum"], 20)
        self.assertEqual(schemas["Question"]["properties"]["query"]["maxLength"], 1000)
        self.assertTrue(schemas["CreateTask"]["properties"]["source_chunk_ids"]["uniqueItems"])
        self.assertTrue(schemas["EditTask"]["properties"]["due_date"]["nullable"])
        self.assertTrue(schemas["LoginInput"]["properties"]["password"]["writeOnly"])
        for path, item in paths.items():
            params = item.get("parameters", [])
            self.assertCountEqual([p["name"] for p in params], re.findall(r"\{([^}]+)\}", path))
            for param in params:
                self.assertEqual((param["in"], param["required"], param["schema"]["type"]),
                                 ("path", True, "integer"))

    def test_offline_assets_and_no_secret_in_spec(self):
        html = self.client.get(DOCS).get_data(as_text=True)
        self.assertIn("SwaggerUIBundle", html)
        self.assertIn(SPEC, html)
        self.assertIn('"validatorUrl": null', html)
        self.assertIn('"persistAuthorization": false', html)
        self.assertNotRegex(html, r'https?://')
        for name in ("swagger-ui-bundle.js", "swagger-ui.css", "favicon-32x32.png"):
            self.assertIn(name, html)
            with self.client.get(DOCS + "/assets/" + name) as result:
                self.assertEqual(result.status_code, 200)
                self.assertGreater(result.content_length, 0)
        self.assertEqual(self.client.get(DOCS + "/assets/index.html").status_code, 404)
        raw = json.dumps(self.spec)
        for secret in (self.app.config["JWT_SECRET_KEY"], "password_hash", "SQLALCHEMY_DATABASE_URI"):
            self.assertNotIn(secret, raw)

    def test_disable_web_docs_but_keep_cli_and_api(self):
        other = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite://",
                            "API_DOCS_ENABLED": False})
        self.addCleanup(other.extensions["embedding_pool"].shutdown)
        for path in [DOCS, SPEC, DOCS + "/assets/swagger-ui.css"]:
            self.assertEqual(other.test_client().get(path).status_code, 404)
        self.assertEqual(other.test_client().get("/api/health").json["status"], "ok")
        result = other.test_cli_runner().invoke(args=["openapi", "print"])
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(json.loads(result.output), self.spec)
        self.assertEqual(self.client.get(SPEC).json, self.spec)


@unittest.skipUnless(VALIDATOR, "安装 requirements-test.txt 启用实际响应与规范对照")
class ResponseTests(unittest.TestCase):
    def test_real_responses_match_documented_schema(self):
        from openapi_schema_validator import OAS30Validator

        app = self.enterContext(isolated_app())
        client = app.test_client()
        spec = client.get(SPEC).json
        password = token_hex(8)
        with app.app_context():
            db.session.add(User(username="demo", password_hash=generate_password_hash(password)))
            db.session.commit()
        headers = {}

        def check(method, path, status, payload=None):
            op = spec["paths"][path][method]
            response = client.open(path, method=method.upper(), json=payload, headers=headers)
            self.assertEqual(response.status_code, status, path)
            desc = op["responses"][str(status)]
            if "$ref" in desc:
                desc = spec["components"]["responses"][desc["$ref"].split("/")[-1]]
            schema = desc["content"]["application/json"]["schema"]
            OAS30Validator({**schema, "components": spec["components"]}).validate(response.json)
            return response.json["data"]

        check("get", "/api/health", 200)
        check("get", "/api/auth/me", 401)
        registration = {"username": "新同学", "password": token_hex(8)}
        check("post", "/api/auth/register", 201, registration)
        check("post", "/api/auth/register", 409, registration)
        check("post", "/api/auth/register", 400, {**registration, "password": "short"})
        login = check("post", "/api/auth/login", 200, {"username": "demo", "password": password})
        headers["Authorization"] = "Bearer " + login["access_token"]
        check("get", "/api/auth/me", 200)
        check("post", "/api/tasks", 400, {"title": ""})
        check("post", "/api/memories/suggest", 200, {"query": "不要记住这次提问。"})
        check("post", "/api/memories/suggest", 400, {"query": " "})
        for path in ("/api/tasks", "/api/documents", "/api/memories"):
            body = spec["paths"][path]["post"]["requestBody"]["content"]["application/json"]["example"]
            check("post", path, 201, body)
            check("get", path, 200)
        check("post", "/api/memories", 409, body)
