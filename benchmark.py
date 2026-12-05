"""Fase 6: acesso directo vs. middleware. Gera raw.csv, runs.csv e payload.csv."""
import argparse, asyncio, csv, json, math, random, threading, time, urllib.request
from collections import Counter
from pathlib import Path

import numpy as np
import psutil

try:
    import httpx
except ImportError:      # alternativa só com a biblioteca padrão
    httpx = None


class Client:
    def __init__(self, concurrency):
        self.c = None
        if httpx:
            lim = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
            self.c = httpx.AsyncClient(limits=lim, timeout=30, trust_env=False)
        else:
            from concurrent.futures import ThreadPoolExecutor
            self.pool = ThreadPoolExecutor(concurrency)
            self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _sync(self, url, headers):
        with self.opener.open(urllib.request.Request(url, headers=headers), timeout=30) as r:
            return r.status, r.read()

    async def get(self, url, headers):
        headers = {**headers, "Accept-Encoding": "identity"}   # mede bytes sem compressão
        if self.c:
            r = await self.c.get(url, headers=headers)
            return r.status_code, r.content
        return await asyncio.get_running_loop().run_in_executor(self.pool, self._sync, url, headers)

    async def close(self):
        if self.c:
            await self.c.aclose()
        else:
            self.pool.shutdown()


async def load(client, url, headers, total, concurrency):
    """Carga em ciclo fechado: cada worker só envia depois de receber a resposta."""
    pending = iter(range(total))
    out = []

    async def worker():
        for _ in pending:
            t0 = time.perf_counter()
            try:
                status, body = await client.get(url, headers)
                ok, size = 200 <= status < 300, len(body)
            except Exception:
                ok, size = False, 0
            out.append(((time.perf_counter() - t0) * 1000, ok, size))

    await asyncio.gather(*(worker() for _ in range(concurrency)))
    return out


class Monitor(threading.Thread):
    """CPU (tempo de CPU / tempo real; 100% = 1 núcleo) e memória RSS do middleware."""
    def __init__(self, pid):
        super().__init__(daemon=True)
        self.root = psutil.Process(pid)
        self.done = threading.Event()
        self.rss = []

    def procs(self):
        return [self.root, *self.root.children(recursive=True)]

    def cpu_seconds(self):
        return sum(sum(p.cpu_times()[:2]) for p in self.procs())

    def sample(self):
        self.rss.append(sum(p.memory_info().rss for p in self.procs()) / 2**20)

    def run(self):
        self.c0, self.t0 = self.cpu_seconds(), time.perf_counter()
        self.sample()
        while not self.done.wait(0.1):
            self.sample()

    def stop(self):
        self.done.set()
        self.join()
        cpu = 100 * (self.cpu_seconds() - self.c0) / (time.perf_counter() - self.t0)
        return cpu, float(np.mean(self.rss)), max(self.rss)


def entropy(symbols):
    counts = Counter(symbols)
    n = sum(counts.values())
    return -sum(c / n * math.log2(c / n) for c in counts.values()) if n else 0.0


def exposure(body, key):
    """H dos bytes (bits/byte) e soma das entropias empíricas dos campos (bits)."""
    data = json.loads(body)
    rows = data[key] if key else data
    rows = rows if isinstance(rows, list) else [rows]

    def flat(obj, prefix=""):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield from flat(v, f"{prefix}.{k}" if prefix else k)
        else:
            yield prefix, json.dumps(obj, sort_keys=True)

    columns = {}
    for row in rows:
        for field, value in flat(row):
            columns.setdefault(field, []).append(value)
    return {"records": len(rows), "fields": len(columns),
            "h_bytes": entropy(body), "h_fields": sum(entropy(v) for v in columns.values())}


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


async def main(a):
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(cfg["seed"])
    urls = {"direct": cfg["direct_url"], "middleware": cfg["middleware_url"]}
    raw, runs, payload = [], [], []

    # Tamanho e entropia: determinísticos, uma resposta por condição
    probe = Client(1)
    for prof, hdr in cfg["profiles"].items():
        for n in cfg["records"]:
            res = {}
            for path, url in urls.items():
                status, body = await probe.get(url.format(n=n), hdr)
                if not 200 <= status < 300:
                    raise SystemExit(f"{path} {prof} n={n}: HTTP {status}")
                res[path] = (len(body), exposure(body, cfg["records_key"]))
            (so, eo), (st, et) = res["direct"], res["middleware"]
            if eo["records"] != et["records"]:
                print(f"AVISO {prof} n={n}: registos {eo['records']} vs {et['records']}")
            payload.append({"profile": prof, "n": n, "records_orig": eo["records"],
                            "records_trans": et["records"], "S_orig": so, "S_trans": st,
                            "delta_D": so - st, "reduction_pct": 100 * (so - st) / so,
                            "fields_orig": eo["fields"], "fields_trans": et["fields"],
                            "H_bytes_orig": eo["h_bytes"], "H_bytes_trans": et["h_bytes"],
                            "H_fields_orig": eo["h_fields"], "H_fields_trans": et["h_fields"]})
    await probe.close()
    write(out / "payload.csv", payload)

    conditions = [(p, n, c) for p in cfg["profiles"] for n in cfg["records"] for c in cfg["concurrency"]]
    for rep in range(1, cfg["repetitions"] + 1):
        rng.shuffle(conditions)                       # ordem aleatória em cada repetição
        for prof, n, conc in conditions:
            paths = list(urls)
            rng.shuffle(paths)                        # evita favorecer sempre o mesmo caminho
            for path in paths:
                url, hdr = urls[path].format(n=n), cfg["profiles"][prof]
                client = Client(conc)
                await load(client, url, hdr, cfg["warmup_requests"], conc)   # descartado
                mon = Monitor(a.pid) if a.pid and path == "middleware" else None
                if mon:
                    mon.start()
                t0 = time.perf_counter()
                res = await load(client, url, hdr, cfg["requests_per_run"], conc)
                wall = time.perf_counter() - t0
                cpu, mem, peak = mon.stop() if mon else ("", "", "")
                await client.close()

                key = {"rep": rep, "path": path, "profile": prof, "n": n, "concurrency": conc}
                raw += [{**key, "latency_ms": ms, "ok": int(ok), "bytes": b} for ms, ok, b in res]
                lat = [ms for ms, ok, _ in res if ok]
                if not lat:
                    raise SystemExit(f"Todos os pedidos falharam: {key}")
                runs.append({**key, "mean_ms": np.mean(lat), "p50_ms": np.percentile(lat, 50),
                             "p95_ms": np.percentile(lat, 95), "rps": len(lat) / wall,
                             "errors": len(res) - len(lat), "cpu_pct": cpu,
                             "rss_mean_mb": mem, "rss_peak_mb": peak})
        write(out / "raw.csv", raw)                    # grava no fim de cada repetição
        write(out / "runs.csv", runs)
        print(f"repetição {rep}/{cfg['repetitions']} concluída", flush=True)

    meta = {"config": cfg, "client": "httpx" if httpx else "urllib+threads",
            "platform": __import__("platform").platform(), "python": __import__("platform").python_version(),
            "cpus": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
            "date": time.strftime("%Y-%m-%d %H:%M:%S")}
    (out / "environment.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.json")
    ap.add_argument("--out", default="results")
    ap.add_argument("--pid", type=int, help="PID do processo do middleware")
    asyncio.run(main(ap.parse_args()))
