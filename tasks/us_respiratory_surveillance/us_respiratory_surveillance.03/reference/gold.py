import contextlib,io,json,runpy
b=io.StringIO()
with contextlib.redirect_stdout(b): runpy.run_path(__file__.replace("gold.py","gold_impl.py"),run_name="__main__")
o=json.loads([x for x in b.getvalue().splitlines() if x.strip()][-1]); a=o["answer"]; fp=o.get("fingerprints",{})
a.update({"additional_week_rows":fp["week53_ilinet_observation_rows"]["correct"],"calendar_join_rows":fp["calendar_join_2025_rows"]["correct"],"additional_week_calendar_rows":fp["valid_week53_calendar_rows"]["correct"]}); o["answer"]={k:a[k] for k in ["weeks_in_2025","additional_week_rows","calendar_join_rows","additional_week_calendar_rows","findings"]}; print(json.dumps(o,sort_keys=True,separators=(",",":")))
