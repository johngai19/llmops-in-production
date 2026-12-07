import asyncio, time, httpx, json, sys
BASE="http://127.0.0.1:8123"
PROMPTS=["用一句话说明空压机润滑油的更换周期。","用一句话说明冷却液更换的注意事项。","用一句话说明空气滤芯清洁的周期。","用一句话说明皮带张紧检查的要点。","说明疏水阀检查的步骤。","说明储气罐排水的频率。","说明电机轴承温度的上限。","说明联轴器对中的检查方法。"]
async def one(c,model,prompt,sem,out):
    async with sem:
        t0=time.perf_counter()
        r=await c.post("/v1/chat/completions",json={"model":model,"messages":[{"role":"user","content":prompt}],"max_tokens":64,"temperature":0},timeout=300)
        r.raise_for_status(); b=r.json()
        out.append({"lat":round(time.perf_counter()-t0,3),"tok":b["usage"]["completion_tokens"]})
async def bench(model,n,conc,prompts,label):
    sem=asyncio.Semaphore(conc); out=[]
    async with httpx.AsyncClient(base_url=BASE) as c:
        t0=time.perf_counter()
        await asyncio.gather(*(one(c,model,prompts[i%len(prompts)],sem,out) for i in range(n)))
        wall=time.perf_counter()-t0
    lats=sorted(x["lat"] for x in out); toks=sum(x["tok"] for x in out)
    print(json.dumps({"label":label,"n":n,"conc":conc,"wall_s":round(wall,2),"rps":round(n/wall,2),"tok_s":round(toks/wall,1),"p50":lats[len(lats)//2],"p95":lats[int(len(lats)*0.95)-1]}),flush=True)
async def main():
    async with httpx.AsyncClient(base_url=BASE) as c:
        model=(await c.get("/v1/models",timeout=30)).json()["data"][0]["id"]
    print("model",model,flush=True)
    for conc in (1,4,8,16):
        await bench(model,16,conc,PROMPTS,f"conc{conc}")
    # prefix repetition: same long shared prefix prompt 8 times vs 8 distinct
    shared="设备维护手册规定，空压机保养分为日常点检、月度保养与年度大修三个层级，各层级有独立的检查表与签字要求。"*3
    await bench(model,8,4,[shared+" 本次问题 润滑油周期是多久"]*8,"prefix_repeat")
    await bench(model,8,4,[shared+f" 本次问题 编号{i}的检查要点是什么" for i in range(8)],"prefix_varied_suffix")
asyncio.run(main())
