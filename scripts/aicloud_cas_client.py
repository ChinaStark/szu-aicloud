"""SZU AICloud 登录、复用会话和查询集群。普通查询不会自动发起 CAS 登录。"""
from __future__ import annotations

import argparse
import base64
import getpass
import json
import os
import secrets
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

import requests
import yaml
from bs4 import BeautifulSoup
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

CAS_LOGIN = "https://authserver.szu.edu.cn/authserver/login"
CONSOLE = "https://console.aicloud.szu.edu.cn"
SERVICE = CONSOLE + "/gateway/ram/api/v1/cas/action/login"
ALLOWED_HOSTS = {"authserver.szu.edu.cn", "console.aicloud.szu.edu.cn"}
AES_CHARS = "ABCDEFGHJKMNPQRSTWXYZabcdefhijkmnprstwxyz2345678"
DEFAULT_CONFIG = Path.home() / ".config" / "szu-aicloud" / "config.yaml"
TEMPLATE = Path(__file__).resolve().parents[1] / "config.example.yaml"
VAULT = "szu-aicloud/console.aicloud.szu.edu.cn"
SLOT = "platform-token"


class ClientError(RuntimeError):
    """Only use static, safe error messages. Do not include response bodies or URLs."""


def config_path(path=None):
    return Path(path or os.getenv("SZU_AICLOUD_CONFIG") or DEFAULT_CONFIG).expanduser()


def init_config(path):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    template = TEMPLATE.read_bytes()
    try:
        with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
            stream.write(template)
    except FileExistsError:
        raise ClientError("配置已存在，未覆盖。请直接编辑个人配置文件。") from None


def read_config(path):
    if not path.exists():
        if path == DEFAULT_CONFIG and not os.getenv("SZU_AICLOUD_CONFIG"):
            return {}
        raise ClientError("找不到指定的配置文件。")
    if os.name == "posix" and path.stat().st_mode & 0o077:
        raise ClientError("个人配置权限过宽，请用 chmod 600 限制为仅本人可读写。")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except (yaml.YAMLError, UnicodeError):
        raise ClientError("配置解析失败，请检查 YAML 引号、缩进和 UTF-8 编码。") from None
    keys = {"username", "password", "cluster_id"}
    if not isinstance(data, dict) or data.keys() - keys or not all(isinstance(v, str) for v in data.values()):
        raise ClientError("配置只接受 username、password、cluster_id，值均需加引号。")
    return data


def vault():
    # Select a native secure backend explicitly. Never fall back to plaintext.
    try:
        if sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring as Backend
        elif sys.platform == "darwin":
            from keyring.backends.macOS import Keyring as Backend
        elif sys.platform.startswith("linux"):
            from keyring.backends.SecretService import Keyring as Backend
        else:
            return None
        return Backend() if Backend.priority > 0 else None
    except Exception:
        return None


def secret(store, action, *args):
    if store is None:
        raise ClientError("系统凭据库不可用。可在单次查询时使用 --cas-once，或由受信环境注入 SZU_AICLOUD_TOKEN。")
    try:
        return getattr(store, action)(VAULT, SLOT, *args)
    except Exception:
        raise ClientError("系统凭据库操作失败，请检查系统密钥环是否已解锁。") from None


def existing_token():
    token = os.getenv("SZU_AICLOUD_TOKEN", "").strip()
    if token:
        return token
    store = vault()
    return secret(store, "get_password") if store is not None else None


def payload(response, code=0):
    status = response.status_code
    if status in (401, 403) or 300 <= status < 400:
        raise ClientError(f"HTTP {status}，会话或权限异常。请核对团队、权限和登录状态，已停止请求。")
    if status != 200:
        raise ClientError(f"平台请求失败，HTTP {status}。")
    try:
        result = response.json()
        if result.get("message", {}).get("code") != code:
            raise ClientError("平台未确认成功，请检查会话、权限和接口版本。")
        return result.get("data")
    except (ValueError, AttributeError):
        raise ClientError("平台未返回预期 JSON，请检查登录状态和接口。") from None


@dataclass
class AicloudClient:
    session: requests.Session = field(repr=False)
    token: str = field(repr=False)

    def request(self, method, path, **kwargs):
        if not path.startswith("/gateway/") or "?" in path or "#" in path:
            raise ClientError("平台 API 路径无效。")
        response = self.session.request(
            method, CONSOLE + path, headers={"token": self.token},
            timeout=20, allow_redirects=False, **kwargs,
        )
        return payload(response)

    def verify(self):
        self.request("GET", "/gateway/ram/api/v1/tenant")

    def clusters(self):
        items = self.request("POST", "/gateway/foundation/api/v1/cluster/action/list")
        if not isinstance(items, list):
            raise ClientError("集群列表结构已变化。")
        return [{"id": str(item["id"]), "name": item.get("name")} for item in items]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.session.close()


def _encrypt_password(password: str, salt: str) -> str:
    """Match encryptPassword in the CAS page's public encrypt.js."""
    key = salt.strip().encode("utf-8")
    if len(key) not in (16, 24, 32):
        raise ClientError("校园登录页的加密参数已变化，未提交密码。")
    prefix = "".join(secrets.choice(AES_CHARS) for _ in range(64))
    iv = "".join(secrets.choice(AES_CHARS) for _ in range(16)).encode("utf-8")
    padder = padding.PKCS7(128).padder()
    data = padder.update((prefix + password).encode("utf-8")) + padder.finalize()
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return base64.b64encode(cipher.update(data) + cipher.finalize()).decode("ascii")


def _cas_login(username: str, password: str) -> AicloudClient:
    """Return a live Session plus platform token; make only one login attempt."""

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    })
    try:
        page = session.get(CAS_LOGIN, params={"service": SERVICE}, timeout=20, allow_redirects=False)
        if page.status_code != 200:
            raise ClientError("无法加载校园认证表单，请在官方页面检查。")
        form = BeautifulSoup(page.text, "html.parser").select_one("#pwdFromId")
        if form is None or form.select_one("#pwdEncryptSalt") is None:
            raise ClientError("校园认证表单已变化或需要额外验证，未提交密码。")
        if form.select_one('input[name="captcha"][required]'):
            raise ClientError("请前往浏览器完成验证码，未提交密码。")
        salt = form.select_one("#pwdEncryptSalt").get("value", "")
        fields = {
            element.get("name"): element.get("value", "")
            for element in form.select('input[type="hidden"][name]')
        }
        fields.update({
            "username": username,
            "password": _encrypt_password(password, salt),
            "captcha": "",
        })
        response = session.post(
            CAS_LOGIN,
            params={"service": SERVICE},
            data=fields,
            headers={"Referer": page.url, "Origin": "https://authserver.szu.edu.cn"},
            allow_redirects=False,
            timeout=20,
        )
        for _ in range(8):
            if response.status_code not in (301, 302, 303, 307, 308) or not response.headers.get("Location"):
                raise ClientError("校园认证未完成，请在浏览器核对账号、验证码或二次验证。")
            target = urljoin(response.url, response.headers["Location"])
            parsed = urlsplit(target)
            if (parsed.scheme != "https" or parsed.hostname not in ALLOWED_HOSTS
                    or parsed.port not in (None, 443) or parsed.username is not None):
                raise ClientError("登录跳转地址异常，已停止。")
            tokens = parse_qs(parsed.query).get("token", [])
            if tokens:
                if parsed.hostname != "console.aicloud.szu.edu.cn":
                    raise ClientError("平台授权目标异常，已停止。")
                return AicloudClient(session=session, token=tokens[0])
            response = session.get(target, allow_redirects=False, timeout=20)
        raise ClientError("校园认证重定向过多，已停止。")
    except requests.RequestException:
        session.close()
        raise ClientError("校园认证网络请求失败，已停止。") from None
    except Exception:
        session.close()
        raise


def login(path):
    config = read_config(path)
    username = config.get("username", "").strip()
    password = config.get("password", "")
    if not username or not password:
        if not sys.stdin.isatty():
            raise ClientError("配置缺少账号或密码。请在交互终端登录或填写个人配置。")
        username = username or input("校园统一身份认证账号 > ").strip()
        password = password or getpass.getpass("校园密码（隐藏输入） > ")
    if not username or not password:
        raise ClientError("账号或密码为空，未发送登录请求。")
    return _cas_login(username, password)


def add_config(parser):
    parser.add_argument("--config", type=Path, help="个人 YAML 路径，默认 ~/.config/szu-aicloud/config.yaml")


def add_session(parser):
    add_config(parser)
    parser.add_argument("--cas-once", action="store_true", help="显式使用一次 CAS 登录完成本次查询，不读写缓存")


def connect(args):
    if getattr(args, "cas_once", False):
        return login(config_path(args.config))
    token = existing_token()
    if not token:
        raise ClientError("没有可用的会话。请先执行 python scripts/aicloud_cas_client.py login，查询不会自动登录。")
    return AicloudClient(requests.Session(), token)


def run(main):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        main()
    except ClientError as exc:
        sys.exit(str(exc))
    except requests.RequestException:
        sys.exit("网络或 TLS 请求失败，已停止。请检查网络和服务状态。")
    except (OSError, EOFError):
        sys.exit("无法读写配置文件或终端，请检查路径和权限。")
    except (TypeError, ValueError, KeyError, AttributeError, IndexError):
        sys.exit("平台响应或配置格式不符合预期，已停止。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for action, help_text in (("init", "创建个人 YAML，已有文件不会覆盖"),
                              ("doctor", "离线检查依赖与配置状态，不连接平台"),
                              ("login", "复用已有会话，首次才登录并将 Token 存入系统凭据库")):
        command = commands.add_parser(action, help=help_text)
        add_config(command)
        if action == "login":
            command.add_argument("--renew", action="store_true", help="显式重新登录一次，验证通过才更新缓存")
    commands.add_parser("status", help="只验证现有平台会话，不触发 CAS")
    commands.add_parser("logout", help="仅清除本机凭据库中的平台 Token")
    add_session(commands.add_parser("clusters", help="列出当前可见集群的 ID 和名称"))
    args = parser.parse_args()
    if args.command == "init":
        path = config_path(args.config)
        init_config(path)
        print(f"已创建个人配置 {path}")
    elif args.command == "doctor":
        path = config_path(args.config)
        config = read_config(path)
        print(f"个人配置 {path}  存在={path.is_file()}")
        print("账号已填={}  密码已填={}  集群已填={}".format(
            *(bool(config.get(k)) for k in ("username", "password", "cluster_id"))))
        print(f"系统凭据库可用={vault() is not None}  环境 Token 已设置={bool(os.getenv('SZU_AICLOUD_TOKEN'))}")
    elif args.command == "logout":
        store = vault()
        if secret(store, "get_password"):
            secret(store, "delete_password")
        print("本机凭据库中的 Token 已清除。环境变量、个人配置和浏览器会话未修改。")
    elif args.command == "login":
        if args.renew and os.getenv("SZU_AICLOUD_TOKEN"):
            raise ClientError("请先清除 SZU_AICLOUD_TOKEN 环境变量再执行 login --renew。")
        token = None if args.renew else existing_token()
        if token:
            with AicloudClient(requests.Session(), token) as client:
                client.verify()
            print("已有平台会话有效，已复用。")
            return
        store = vault()
        if store is None:
            raise ClientError("系统凭据库不可用，未发起登录。请使用单次查询 --cas-once 或环境 Token。")
        with login(config_path(args.config)) as client:
            client.verify()
            secret(store, "set_password", client.token)
        print("平台会话验证成功，Token 已保存到系统凭据库。")
    elif args.command == "status":
        with connect(args) as client:
            client.verify()
        print("平台会话有效。")
    elif args.command == "clusters":
        with connect(args) as client:
            print(json.dumps(client.clusters(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run(main)
