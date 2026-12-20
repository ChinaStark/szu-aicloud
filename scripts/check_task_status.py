"""查询深大智算调试任务。默认只列第一页，可按 ID 批量查询或按完整名称查找。"""
import argparse
import json

from aicloud_cas_client import ClientError, add_session, config_path, connect, read_config, run

API_PATH = "/gateway/training/api/v1/job/debug/action/page"
PAGE_SIZE = 100


def summarize(job):
    started = job.get("startedTime")
    state = job.get("state")
    return {
        "id": str(job["id"]),
        "name": job.get("jobName"),
        "state": state,
        "instance_started": str(state).lower() == "running" and started not in (None, "", 0, "0"),
        "started_time": started,
        "gpu_spec": job.get("powerConfName"),
        "team": job.get("teamName"),
        "created_time": job.get("createTime"),
    }


def jobs(client, cluster_id, ids=(), name=None, all_pages=False):
    wanted = set(ids)
    found = {}
    page = 1
    while True:
        data = client.request("POST", API_PATH, json={
            "pageNum": page, "pageSize": PAGE_SIZE, "clusterId": cluster_id,
            "jobType": "training", "jobSubTypes": "training-debug,notebook-job,teaching-notebook-job",
        })
        if not isinstance(data, dict) or not isinstance(data.get("list"), list):
            raise ClientError("任务列表结构已变化。")
        total = int(data["total"])
        for job in data["list"]:
            jid = str(job["id"])
            if wanted and jid not in wanted:
                continue
            if name is not None and job.get("jobName") != name:
                continue
            found[jid] = summarize(job)
        if wanted and wanted.issubset(found):
            break
        if not wanted and name is None and not all_pages:
            break
        if not data["list"] or page * PAGE_SIZE >= total:
            break
        page += 1
    if name is not None and len(found) > 1:
        raise ClientError("发现重名任务，请按 --job-id 查询。")
    if name is not None and not found:
        raise ClientError("指定集群下未找到该名称，请核对团队和集群。")
    return {"cluster_id": cluster_id, "cluster_total": total,
            "jobs": list(found.values()), "missing_ids": sorted(wanted - found.keys())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_session(parser)
    parser.add_argument("--cluster-id", help="集群 ID，优先于个人 YAML")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--job-id", nargs="+", help="一个或多个完整任务 ID，以空格分隔")
    target.add_argument("--name", help="精确任务名，跨页查询")
    target.add_argument("--all", action="store_true", help="读取该集群所有页")
    args = parser.parse_args()
    cluster_id = args.cluster_id or read_config(config_path(args.config)).get("cluster_id")
    if not cluster_id:
        parser.error("请通过 --cluster-id 或个人 YAML 指定集群。用 aicloud_cas_client.py clusters 查看。")
    with connect(args) as client:
        result = jobs(client, cluster_id, args.job_id or [], args.name, args.all)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["missing_ids"]:
        raise SystemExit(3)


if __name__ == "__main__":
    run(main)
