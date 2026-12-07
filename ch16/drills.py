"""第 19 章运行演练 四类故障的触发、观测与恢复验证。

每类演练在进程内模拟故障注入，打印观测值与恢复判定。
"""
def drill_gateway_down():
    primary_ok=False; fallback_ok=True
    served="fallback" if not primary_ok and fallback_ok else "primary"
    print(f"drill=gateway_down served_by={served} recovered={served=='fallback'}")
def drill_backend_timeout():
    latencies=[120,4800,5100]; timeout_ms=3000
    timed_out=sum(1 for x in latencies if x>timeout_ms)
    print(f"drill=backend_timeout requests={len(latencies)} timed_out={timed_out} action=circuit_open_then_half_open")
def drill_cache_stampede():
    keys=100; distinct=7
    print(f"drill=cache_stampede requests={keys} distinct_keys={distinct} coalesced={keys-distinct} action=singleflight_and_jittered_ttl")
def drill_eval_gate_block():
    scores=[1.0,1.0,0.0]; threshold=0.5
    blocked=min(scores)<threshold
    print(f"drill=eval_gate_block scores={scores} blocked={blocked} action=hold_release_and_inspect_failed_case")
if __name__=="__main__":
    drill_gateway_down(); drill_backend_timeout(); drill_cache_stampede(); drill_eval_gate_block()
