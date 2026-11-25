import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from a9f_gold_core import sales_balance

def rename_keys(obj):
    mapping = {'comparison_total_gbp': 'prior_summary_total_gbp', 'multiline_groups': 'group_count', 'sales_total_gbp': 'complete_sales_total_gbp', 'shortfall_pct': 'comparison_gap_pct', 'spend_lines': 'sales_line_count', 'shortcut_gap_gbp': 'comparison_gap_gbp', 'top_multiline_keys': 'largest_groups'}
    if isinstance(obj, dict): return {(mapping.get(k) or k): rename_keys(v) for k,v in obj.items()}
    if isinstance(obj, list): return [rename_keys(v) for v in obj]
    return obj

if __name__ == "__main__":
    answer, fingerprints = sales_balance('2012-04', '2018-12')
    answer, fingerprints = rename_keys(answer), rename_keys(fingerprints)
    print(json.dumps({"task_id": 'uk_gcloud_saas.02', "answer": answer, "fingerprints": fingerprints},sort_keys=True,separators=(",", ":")))
