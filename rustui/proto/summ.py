import sys,json
for l in open(sys.argv[1]):
    if not l.startswith('{'): continue
    d=json.loads(l); r=d['r']; s=r.get('summary') or {}; m=r.get('main_thread_ms') or {}
    print(f"{d['variant']:7} {str(d['rep']):10} load {d['load']:5} fps {s.get('fps_avg')} p50 {s.get('p50')} p95 {s.get('p95')} p99 {s.get('p99')} max {s.get('max')} >33ms {s.get('over33')} >100ms {s.get('over100')} cpuR% {r.get('renderer_cpu_pct')} gpu% {r.get('gpu_cpu_pct')} layout_ms {m.get('layout')} script_ms {m.get('script')} rssR {r['rss_mb']['renderer_end']} gpuMB {r['rss_mb']['gpu_end']} err {r.get('js_err')}")
