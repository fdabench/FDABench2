
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fetch_authoritative_pdfs import _append_manifest, fetch_one
from _common import SCENARIO_DIR, ensure_dir, DOCUMENT_LAYERS


RECOVER_TARGETS: list[tuple[str, str, str, str, int]] = [
    ("ftc_commercial_surveillance", "ftc_data_brokers_2014_wb",
     "https://web.archive.org/web/2022id_/https://www.ftc.gov/system/files/documents/reports/data-brokers-call-transparency-accountability-report-federal-trade-commission-may-2014/140527databrokerreport.pdf",
     "pdf", 500_000),
    ("ftc_commercial_surveillance", "ftc_cross_device_2017_wb",
     "https://web.archive.org/web/2022id_/https://www.ftc.gov/system/files/documents/reports/cross-device-tracking-federal-trade-commission-staff-report-january-2017/ftc_cross-device_tracking_report_1-23-17.pdf",
     "pdf", 500_000),
    ("eu_dsa_dma", "dsa_eli_pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=OJ:L_2022.277.01.0001.01.ENG",
     "pdf", 500_000),
    ("gdpr_adtech_guidance", "gdpr_eli_pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=OJ:L_2016.119.01.0001.01.ENG",
     "pdf", 500_000),
    ("eu_ai_act", "ai_act_eli_pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=OJ:L_202401689",
     "pdf", 500_000),
    ("iab_techlab", "mraid_3_0_wb",
     "https://web.archive.org/web/2020id_/https://iabtechlab.com/wp-content/uploads/2018/06/MRAID_3.0_FINAL.pdf",
     "pdf", 300_000),
    ("iab_techlab", "vast_4_3_wb",
     "https://web.archive.org/web/2023id_/https://iabtechlab.com/wp-content/uploads/2022/05/VAST_4.3.pdf",
     "pdf", 300_000),
    ("avazu_ctr", "afm_attention_factorization_1708_04617",
     "https://arxiv.org/pdf/1708.04617.pdf",
     "pdf", 300_000),
    ("avazu_ctr", "xdeepfm_1803_05170",
     "https://arxiv.org/pdf/1803.05170.pdf",
     "pdf", 300_000),
    ("avazu_ctr", "ffm_field_aware_2017",
     "https://arxiv.org/pdf/1701.04099.pdf",
     "pdf", 200_000),
    ("mind_news_rec", "lstur_news_rec_acl_2019",
     "https://arxiv.org/pdf/1906.06606.pdf",
     "pdf", 300_000),
    ("mind_news_rec", "nrms_news_rec_2019",
     "https://arxiv.org/pdf/1907.04676.pdf",
     "pdf", 300_000),
    ("amazon_query_product", "dssm_query_doc_arxiv_2010_03099",
     "https://arxiv.org/pdf/2010.03099.pdf",
     "pdf", 300_000),
    ("amazon_query_product", "colbert_passage_arxiv_2004_12832",
     "https://arxiv.org/pdf/2004.12832.pdf",
     "pdf", 300_000),
    ("amazon_query_product", "splade_passage_arxiv_2107_05720",
     "https://arxiv.org/pdf/2107.05720.pdf",
     "pdf", 300_000),
    ("gdpr_adtech_guidance", "edpb_targeting_social_media_wb",
     "https://web.archive.org/web/2024id_/https://www.edpb.europa.eu/sites/default/files/files/file1/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf",
     "pdf", 500_000),
    ("ftc_commercial_surveillance", "nist_ai_rmf_playbook_v1_alt",
     "https://airc.nist.gov/airmf-resources/playbook/",
     "html", 30_000),
    ("ftc_commercial_surveillance", "nist_sp_800_122_pii_pdf",
     "https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication800-122.pdf",
     "pdf", 500_000),
    ("eu_ai_act", "ai_act_qa_jrc_2024",
     "https://digital-strategy.ec.europa.eu/en/library/communication-fostering-european-approach-artificial-intelligence",
     "html", 20_000),
    ("us_state_privacy", "doj_google_remedies_2025",
     "https://storage.courtlistener.com/recap/gov.uscourts.dcd.223205/gov.uscourts.dcd.223205.1276.0_2.pdf",
     "pdf", 500_000),
]


def main() -> int:
    print(f"[v7-recover] {len(RECOVER_TARGETS)} targets", flush=True)
    results = []
    for i, (sid, key, url, kind, mb) in enumerate(RECOVER_TARGETS, 1):
        if sid not in DOCUMENT_LAYERS:
            print(f"  [{i:>2}/{len(RECOVER_TARGETS)}] {sid}/{key} -> SKIP unknown", flush=True)
            continue
        ensure_dir(SCENARIO_DIR / "output" / "documents")
        rec = fetch_one(sid, key, url, kind, mb)
        status = rec.get("status")
        size = rec.get("bytes", 0)
        if status in ("ok", "wayback", "already_present"):
            print(f"  [{i:>2}/{len(RECOVER_TARGETS)}] {sid}/{key}: {status} ({size/1000:.1f} KB)", flush=True)
        else:
            print(f"  [{i:>2}/{len(RECOVER_TARGETS)}] {sid}/{key}: {status} - {rec.get('reason','')}", flush=True)
        _append_manifest(sid, rec)
        results.append(rec)
        time.sleep(0.6)

    ok = [r for r in results if r.get("status") in ("ok", "wayback", "already_present")]
    bad = [r for r in results if r.get("status") == "unfetchable"]
    total_bytes = sum(r.get("bytes", 0) for r in ok)
    print(f"\n[v7-recover summary] captured {len(ok)}/{len(results)} "
          f"({total_bytes/1_000_000:.1f} MB); unfetchable {len(bad)}", flush=True)

    report_path = SCENARIO_DIR / "output" / "summary" / "fetch_corpus_v7_recover_report.json"
    ensure_dir(report_path.parent)
    report_path.write_text(json.dumps({
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "attempts": len(results),
        "ok_count": len(ok),
        "unfetchable_count": len(bad),
        "total_bytes_captured": total_bytes,
        "results": results,
    }, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
