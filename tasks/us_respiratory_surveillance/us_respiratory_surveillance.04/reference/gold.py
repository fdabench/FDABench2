import contextlib,io,json,runpy
b=io.StringIO()
with contextlib.redirect_stdout(b): runpy.run_path(__file__.replace("gold.py","gold_impl.py"),run_name="__main__")
o=json.loads([x for x in b.getvalue().splitlines() if x.strip()][-1]); a=o["answer"]; fp=o.get("fingerprints",{})
a.update({"wyoming_participation":fp["wyoming_participation_flag"]["correct"],"wyoming_fact_rows":fp["wyoming_rsv_fact_rows"]["correct"]}); o["answer"]={k:a[k] for k in ["flagged_entities","fact_entities","wyoming_status","wyoming_participation","wyoming_fact_rows"]}; print(json.dumps(o,sort_keys=True,separators=(",",":")))
