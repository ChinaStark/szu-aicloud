"""列出可访问的存储，或单个存储目录的直接子项，不递归、不修改文件。"""
import argparse
import json

from aicloud_cas_client import CONSOLE, ClientError, add_session, connect, payload, run

FOUNDATION = "/gateway/foundation/api/v1"
FILE_PROXY = "/gateway/file-proxy/api/v1/list"
PAGE_SIZE = 100


def storages(client):
    result = []
    for cluster in client.clusters():
        page = 1
        while True:
            data = client.request("POST", FOUNDATION + "/buckets/team-user-storage/action/page", json={
                "clusterId": cluster["id"], "pageNum": page, "pageSize": PAGE_SIZE,
            })
            if not isinstance(data, dict) or not isinstance(data.get("list"), list):
                raise ClientError("存储列表结构已变化。")
            for item in data["list"]:
                parts = item["bucketPath"].strip("/").split("/")
                if len(parts) < 2 or any(p in ("", ".", "..") for p in parts):
                    raise ClientError("平台返回的挂载路径格式异常。")
                result.append({
                    "cluster_id": cluster["id"], "cluster": cluster["name"],
                    "storage_id": str(item["id"]), "storage": item.get("name"),
                    "mount_path": "/share/" + "/".join(parts),
                })
            if not data["list"] or page * PAGE_SIZE >= int(data["total"]):
                break
            page += 1
    return result


def resolve_directory(mount, path):
    path = path.replace("\\", "/").rstrip("/")
    if path == mount:
        path = ""
    elif path.startswith(mount + "/"):
        path = path[len(mount) + 1:]
    elif path.startswith("/share/") or path == "/share":
        raise ClientError("挂载路径与所选存储不一致。")
    path = path.lstrip("/")
    if any(p in ("", ".", "..") for p in path.split("/") if path) or any(c in path for c in "\x00*?[]"):
        raise ClientError("目录含无效分段或通配符。")
    bucket, root = mount.removeprefix("/share/").split("/", 1)
    return bucket, root + "/" + (path + "/" if path else "")


def directory(client, storage, path, limit):
    bucket, folder = resolve_directory(storage["mount_path"], path)
    token = client.request("POST", FOUNDATION + "/buckets/file-storage/file-proxy/action/token",
                           json={"crName": bucket, "expires": 3600, "pathList": [folder]})
    if not isinstance(token, str) or not token:
        raise ClientError("未获得指定目录的文件代理授权。")
    page = 1
    entries = []
    while True:
        response = client.session.get(
            CONSOLE + FILE_PROXY,
            params={"bucketName": bucket, "storageType": "filesystem", "dir": folder,
                    "pageNumber": page, "pageSize": PAGE_SIZE, "region": storage["cluster_id"]},
            headers={"Authorization": "Bearer " + token}, timeout=20, allow_redirects=False,
        )
        data = payload(response, 200)
        if not isinstance(data, dict) or not isinstance(data.get("fileList"), list):
            raise ClientError("目录响应结构已变化。")
        total = int(data["totalCount"])
        for item in data["fileList"]:
            is_dir = bool(item.get("directory"))
            entries.append({"name": item["fileName"], "type": "directory" if is_dir else "file",
                            "size_bytes": None if is_dir else item.get("size"), "updated": item.get("updateTime")})
            if limit is not None and len(entries) >= limit:
                break
        if not data["fileList"] or page * PAGE_SIZE >= total or (limit is not None and len(entries) >= limit):
            break
        page += 1
    return {**storage, "directory": path, "total": total, "shown": len(entries), "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_session(parser)
    parser.add_argument("--storage-id", help="先不带参数运行，查看可选 ID 和挂载路径")
    parser.add_argument("--path", help="相对于存储根目录的路径，或完整 /share/... 挂载路径")
    limits = parser.add_mutually_exclusive_group()
    limits.add_argument("--limit", type=int, default=100, help="显示条数上限，默认 100")
    limits.add_argument("--all", action="store_true", help="列出本目录所有页")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit 必须为正整数")
    if args.path is not None and not args.storage_id:
        parser.error("请先指定 --storage-id")
    with connect(args) as client:
        result = storages(client)
        if args.storage_id:
            choices = [s for s in result if s["storage_id"] == args.storage_id]
            if len(choices) != 1:
                raise ClientError("存储 ID 不存在或不唯一，请核对存储列表。")
            result = directory(client, choices[0], args.path or "/", None if args.all else args.limit)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    run(main)
