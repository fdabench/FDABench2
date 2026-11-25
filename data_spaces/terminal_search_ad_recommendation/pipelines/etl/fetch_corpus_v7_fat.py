
from __future__ import annotations

import datetime as dt
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fetch_authoritative_pdfs import _append_manifest, fetch_one
from _common import SCENARIO_DIR, ensure_dir, DOCUMENT_LAYERS


FAT_TARGETS: list[tuple[str, str, str, str, int]] = [
    ("avazu_ctr", "wide_and_deep_1606_07792",
     "https://arxiv.org/pdf/1606.07792.pdf",
     "pdf", 300_000),
    ("avazu_ctr", "deepfm_1703_04247",
     "https://arxiv.org/pdf/1703.04247.pdf",
     "pdf", 300_000),
    ("avazu_ctr", "din_1706_06978",
     "https://arxiv.org/pdf/1706.06978.pdf",
     "pdf", 300_000),
    ("avazu_ctr", "dien_1809_03672",
     "https://arxiv.org/pdf/1809.03672.pdf",
     "pdf", 300_000),
    ("avazu_ctr", "dlrm_facebook_1906_00091",
     "https://arxiv.org/pdf/1906.00091.pdf",
     "pdf", 300_000),
    ("avazu_ctr", "autoint_1810_11921",
     "https://arxiv.org/pdf/1810.11921.pdf",
     "pdf", 300_000),
    ("mind_news_rec", "neuralcf_1708_05031",
     "https://arxiv.org/pdf/1708.05031.pdf",
     "pdf", 300_000),
    ("mind_news_rec", "sasrec_1808_09781",
     "https://arxiv.org/pdf/1808.09781.pdf",
     "pdf", 300_000),
    ("mind_news_rec", "bert4rec_1904_06690",
     "https://arxiv.org/pdf/1904.06690.pdf",
     "pdf", 300_000),
    ("mind_news_rec", "session_rnn_1511_06939",
     "https://arxiv.org/pdf/1511.06939.pdf",
     "pdf", 300_000),
    ("mind_news_rec", "ncf_followup_1808_05163",
     "https://arxiv.org/pdf/1808.05163.pdf",
     "pdf", 300_000),
    ("amazon_query_product", "two_tower_youtube_recs_1908_06520",
     "https://arxiv.org/pdf/1908.06520.pdf",
     "pdf", 300_000),
    ("amazon_query_product", "deep_neural_youtube_recs_2016",
     "https://arxiv.org/pdf/2202.12483.pdf",
     "pdf", 300_000),
    ("tiktok_ads", "monolith_realtime_recs_2209_07663",
     "https://arxiv.org/pdf/2209.07663.pdf",
     "pdf", 300_000),

    ("eu_ai_act", "celex_32024r1689_pdf_v2",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=OJ:L_202401689",
     "pdf", 500_000),
    ("eu_dsa_dma", "dsa_celex_32022r2065_pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32022R2065",
     "pdf", 500_000),
    ("eu_dsa_dma", "dma_celex_32022r1925_pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32022R1925",
     "pdf", 300_000),
    ("gdpr_adtech_guidance", "gdpr_celex_32016r0679_pdf",
     "https://eur-lex.europa.eu/legal-content/EN/TXT/PDF/?uri=CELEX:32016R0679",
     "pdf", 500_000),

    ("ftc_commercial_surveillance", "nist_ai_rmf_playbook_companion",
     "https://airc.nist.gov/AI_RMF_Knowledge_Base/Playbook/NIST_AI_RMF_Playbook.pdf",
     "pdf", 500_000),
    ("ftc_commercial_surveillance", "nist_privacy_framework_1_1_draft",
     "https://nvlpubs.nist.gov/nistpubs/CSWP/NIST.CSWP.10.ipd.pdf",
     "pdf", 300_000),

    ("ftc_commercial_surveillance", "ftc_data_brokers_2014",
     "https://www.ftc.gov/system/files/documents/reports/data-brokers-call-transparency-accountability-report-federal-trade-commission-may-2014/140527databrokerreport.pdf",
     "pdf", 1_000_000),
    ("ftc_commercial_surveillance", "ftc_cross_device_2017",
     "https://www.ftc.gov/system/files/documents/reports/cross-device-tracking-federal-trade-commission-staff-report-january-2017/ftc_cross-device_tracking_report_1-23-17.pdf",
     "pdf", 500_000),
    ("ftc_commercial_surveillance", "ftc_internet_things_2015",
     "https://www.ftc.gov/system/files/documents/reports/federal-trade-commission-staff-report-november-2013-workshop-entitled-internet-things-privacy/150127iotrpt.pdf",
     "pdf", 500_000),

    ("iab_techlab", "mraid_3_0_final_pdf",
     "https://iabtechlab.com/wp-content/uploads/2018/06/MRAID_3.0_FINAL.pdf",
     "pdf", 300_000),
    ("iab_techlab", "openrtb_v2_6_final_pdf",
     "https://iabtechlab.com/wp-content/uploads/2022/04/OpenRTB-2-6_FINAL.pdf",
     "pdf", 800_000),
    ("iab_techlab", "vast_4_3_pdf",
     "https://iabtechlab.com/wp-content/uploads/2022/05/VAST_4.3.pdf",
     "pdf", 300_000),
    ("iab_techlab", "podcast_measurement_2_0_pdf",
     "https://iabtechlab.com/wp-content/uploads/2017/12/Podcast_Measurement_v2-Dec-20-2017.pdf",
     "pdf", 300_000),
    ("iab_techlab", "ott_iot_video_glossary_pdf",
     "https://iabtechlab.com/wp-content/uploads/2018/03/IAB-OTT-IoT-Video-Streams-Glossary-MARCH-2018.pdf",
     "pdf", 300_000),

    ("gdpr_adtech_guidance", "edpb_guidelines_08_2020_targeting",
     "https://www.edpb.europa.eu/sites/default/files/files/file1/edpb_guidelines_082020_on_the_targeting_of_social_media_users_en.pdf",
     "pdf", 500_000),
    ("gdpr_adtech_guidance", "edpb_guidelines_05_2020_consent",
     "https://www.edpb.europa.eu/sites/default/files/files/file1/edpb_guidelines_202005_consent_en.pdf",
     "pdf", 300_000),

    ("gdpr_adtech_guidance", "ico_adtech_report_2019",
     "https://ico.org.uk/media/about-the-ico/documents/2615156/adtech-real-time-bidding-report-201906-dl191220.pdf",
     "pdf", 500_000),
    ("gdpr_adtech_guidance", "ico_age_appropriate_design",
     "https://ico.org.uk/media/for-organisations/guide-to-data-protection/key-data-protection-themes/age-appropriate-design-a-code-of-practice-for-online-services-2-1.pdf",
     "pdf", 500_000),

    ("apple_att_framework", "apple_dp_overview_paper",
     "https://www.apple.com/privacy/docs/Differential_Privacy_Overview.pdf",
     "pdf", 200_000),
    ("google_privacy_sandbox", "google_topics_api_taxonomy_v2_md",
     "https://raw.githubusercontent.com/patcg-individual-drafts/topics/main/taxonomy_v2.md",
     "md", 50_000),

    ("schema_org_vocab", "schema_org_full_ttl",
     "https://schema.org/version/latest/schemaorg-current-https.ttl",
     "ttl", 500_000),

    ("us_state_privacy", "doj_v_google_search_2024_ruling",
     "https://storage.courtlistener.com/recap/gov.uscourts.dcd.223205/gov.uscourts.dcd.223205.1033.0_2.pdf",
     "pdf", 500_000),

    ("us_state_privacy", "cppa_final_regs_2023_text_pdf",
     "https://cppa.ca.gov/regulations/pdf/cppa_regs.pdf",
     "pdf", 200_000),
]


def main() -> int:
    print(f"[v7-fat] {len(FAT_TARGETS)} fat targets", flush=True)
    results = []
    for i, (sid, key, url, kind, mb) in enumerate(FAT_TARGETS, 1):
        if sid not in DOCUMENT_LAYERS:
            print(f"  [{i:>2}/{len(FAT_TARGETS)}] {sid}/{key} -> SKIP unknown source", flush=True)
            results.append({"source_id": sid, "slice_key": key, "status": "unfetchable",
                            "reason": "unknown_source_id_in_DOCUMENT_LAYERS"})
            continue
        ensure_dir(SCENARIO_DIR / "output" / "documents")
        rec = fetch_one(sid, key, url, kind, mb)
        status = rec.get("status")
        size = rec.get("bytes", 0)
        if status in ("ok", "wayback", "already_present"):
            print(f"  [{i:>2}/{len(FAT_TARGETS)}] {sid}/{key}: {status} ({size/1000:.1f} KB)", flush=True)
        else:
            print(f"  [{i:>2}/{len(FAT_TARGETS)}] {sid}/{key}: {status} - {rec.get('reason','')}", flush=True)
        _append_manifest(sid, rec)
        results.append(rec)
        time.sleep(0.6)

    ok = [r for r in results if r.get("status") in ("ok", "wayback", "already_present")]
    bad = [r for r in results if r.get("status") == "unfetchable"]
    total_bytes = sum(r.get("bytes", 0) for r in ok)
    print(f"\n[v7-fat summary] captured {len(ok)}/{len(results)} "
          f"({total_bytes/1_000_000:.1f} MB); unfetchable {len(bad)}", flush=True)
    for r in bad:
        print(f"  unfetchable: {r.get('source_id')}/{r.get('slice_key')} - {r.get('reason','')}",
              flush=True)

    report_path = SCENARIO_DIR / "output" / "summary" / "fetch_corpus_v7_fat_report.json"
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
