from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd

from archive.EnvGenerationSkills.skills.datacollect.scripts.base import BaseSkill
from archive.EnvGenerationSkills.skills.datacollect.scripts.crawl import CrawlClient
from archive.EnvGenerationSkills.skills.datacollect.scripts.http import HttpClient
from archive.EnvGenerationSkills.skills.datacollect.scripts.storage import save_csv, save_text

logger = logging.getLogger("datacollect.behavior")

STATES = ["Current", "30d", "60d", "90d", "120d+", "Foreclosure", "REO", "Prepaid"]

PERF_COLS = [
    "loan_seq_num",
    "monthly_rpt_prd",
    "current_upb",
    "dlq_status",
    "loan_age",
    "rem_months_legal_mat",
    "repurchase_flag",
    "modification_flag",
    "zero_balance_code",
    "zero_balance_eff_date",
    "current_int_rate",
    "current_deferred_upb",
    "ddlpi",
    "mi_recoveries",
    "net_sale_proceeds",
    "non_mi_recoveries",
    "expenses",
    "legal_costs",
    "maint_pres_costs",
    "taxes_ins",
    "misc_expenses",
    "actual_loss",
    "modification_cost",
    "step_mod_flag",
    "deferred_payment_mod",
    "eltv",
    "zero_bal_rem_upb",
    "dlq_acrd_int",
    "borrower_assistance_status_code",
    "curr_month_mod_cost",
    "int_bearing_upb",
    "col_31",
]

CFPB_API = "https://www.consumerfinance.gov/data-research/consumer-complaints/search/api/v1/"
CFPB_ENFORCEMENT_URL = "https://www.consumerfinance.gov/enforcement/actions/"
SEC_LIT_BASE = "https://www.sec.gov/litigation/litreleases"
SEC_SEARCH_API = "https://efts.sec.gov/LATEST/search-index"
CENSUS_BASE = "https://api.census.gov/data"
DOJ_FAIR_LENDING_URL = "https://www.justice.gov/crt/fair-lending"
FFIEC_CRA_URL = "https://www.ffiec.gov/craratings.htm"
HMDA_API = "https://ffiec.cfpb.gov/api/data-browser-api/view/aggregations"
SEC_HEADERS = {"User-Agent": "banking analysis research@example.org"}


class _HousingMortgageSkill(BaseSkill):
    scenario_id = "us_mortgage"


def _dlq_to_state(code: str) -> str:
    value = str(code).strip().upper()
    if value in ("", "XX", "999", "9999"):
        return "Current"
    if value in ("RA", "F", "FC"):
        return "Foreclosure"
    if value == "R":
        return "REO"
    try:
        number = int(value)
    except ValueError:
        return "Current"
    if number == 0:
        return "Current"
    if number == 1:
        return "30d"
    if number == 2:
        return "60d"
    if number == 3:
        return "90d"
    return "120d+"


class FreddieMacLoansSkill(_HousingMortgageSkill):
    skill_id = "s06_freddie_mac_loans"
    description = "Freddie Mac SFLLD: transition matrix + default curves + loan trajectories"
    priority = "P0"
    data_domain = "behavior"
    output_slug = "loans"

    async def fetch(self) -> None:
        data_path = self.skill_cfg.get("sflld_data_path", "")
        if data_path and not data_path.startswith("${"):
            perf_files = list(Path(data_path).rglob("historical_data_time_*.txt"))
            self.logger.info("SFLLD: %d performance files at %s", len(perf_files), data_path)
        else:
            self.logger.warning(
                "sflld_data_path not set. Download from https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset"
            )

    async def transform(self) -> None:
        data_path = self.skill_cfg.get("sflld_data_path", "")
        if not data_path or data_path.startswith("${"):
            raise FileNotFoundError("sflld_data_path is not configured; download the Freddie Mac SFLLD first")
        await self._transform(Path(data_path))

    async def _transform(self, data_dir: Path) -> None:
        perf_files = sorted(data_dir.rglob("historical_data_time_*.txt"))
        perf_files += [path for path in sorted(data_dir.rglob("time_*.txt")) if path not in perf_files]
        perf_files += [path for path in sorted(data_dir.rglob("*_svcg_*.txt")) if path not in perf_files]

        if not perf_files:
            raise FileNotFoundError(f"no SFLLD performance files found in {data_dir}")

        chunk_size = self.skill_cfg.get("chunk_size", 500_000)
        sample_size = self.skill_cfg.get("sample_size", 500)
        tm_counts = pd.DataFrame(0, index=STATES, columns=STATES)
        sample_frames: list[pd.DataFrame] = []

        for perf_file in perf_files:
            try:
                for chunk in pd.read_csv(
                    perf_file,
                    sep="|",
                    header=None,
                    names=PERF_COLS,
                    usecols=range(len(PERF_COLS)),
                    chunksize=chunk_size,
                    dtype=str,
                    on_bad_lines="skip",
                    low_memory=False,
                ):
                    chunk = chunk.dropna(subset=["loan_seq_num", "dlq_status"])
                    chunk["state"] = chunk["dlq_status"].apply(_dlq_to_state)
                    chunk.loc[chunk["zero_balance_code"].fillna("") == "01", "state"] = "Prepaid"

                    chunk_sorted = chunk.sort_values(["loan_seq_num", "loan_age"])
                    chunk_sorted["prev_state"] = chunk_sorted.groupby("loan_seq_num")["state"].shift(1)
                    pairs = chunk_sorted.dropna(subset=["prev_state"])
                    for (prev, curr), count in pairs.groupby(["prev_state", "state"]).size().items():
                        if prev in STATES and curr in STATES:
                            tm_counts.loc[prev, curr] += int(count)

                    if len(sample_frames) < sample_size:
                        sample_frames.append(
                            chunk[
                                [
                                    "loan_seq_num",
                                    "monthly_rpt_prd",
                                    "state",
                                    "current_upb",
                                    "eltv",
                                    "current_int_rate",
                                    "loan_age",
                                    "dlq_status",
                                ]
                            ].head(200)
                        )
            except Exception as exc:
                self.logger.warning("Error processing %s: %s", perf_file.name, exc)

        row_sums = tm_counts.sum(axis=1)
        tm_norm = tm_counts.div(row_sums.replace(0, 1), axis=0).round(6)
        save_csv(
            tm_norm.reset_index().rename(columns={"index": "from_state"}),
            self._processed_dir / "transition_matrix.csv",
        )

        if sample_frames:
            traj = pd.concat(sample_frames, ignore_index=True).drop_duplicates(
                subset=["loan_seq_num", "monthly_rpt_prd"]
            )
            save_csv(traj, self._processed_dir / "loan_trajectories_sample.csv")

        pd.DataFrame(
            columns=["vintage_year", "fico_band", "ltv_band", "loan_age_month", "cum_default_rate", "n_loans"]
        ).to_csv(self._processed_dir / "default_curves_by_cohort.csv", index=False)


class CFPBComplaintsSkill(_HousingMortgageSkill):
    skill_id = "s10_cfpb_complaints"
    description = "CFPB Consumer Complaint Database: mortgage complaints + narratives"
    priority = "P1"
    data_domain = "behavior"
    output_slug = "complaints"

    async def fetch(self) -> None:
        import shutil

        product = self.skill_cfg.get("product", "Mortgage")
        state = self.skill_cfg.get("state", "NY")
        start_year = int(self.skill_cfg.get("start_year", 2015))
        end_year = int(self.skill_cfg.get("end_year", 2026))
        sample_per_year = int(self.skill_cfg.get("narrative_sample_per_year", 100))
        bulk_url = self.skill_cfg.get("bulk_download_url", "")

        yearly_dir = self._raw_dir / "complaints_by_year"
        narratives_dir = self._raw_dir / "complaint_narratives"
        if yearly_dir.exists():
            shutil.rmtree(yearly_dir)
        if narratives_dir.exists():
            shutil.rmtree(narratives_dir)
        yearly_dir.mkdir(parents=True, exist_ok=True)
        narratives_dir.mkdir(parents=True, exist_ok=True)
        archive_path = self._raw_dir / "complaints.csv.zip"

        if not bulk_url:
            self.logger.warning("bulk_download_url not configured for CFPB complaints")
            return

        async with HttpClient() as http:
            if not archive_path.exists():
                self.logger.info("Downloading CFPB complaints bulk archive...")
                await http.download_file(bulk_url, archive_path)

        complaints_df = self._filter_complaints_from_bulk_archive(
            archive_path,
            product=product,
            state=state,
            start_year=start_year,
            end_year=end_year,
        )
        if complaints_df.empty:
            self.logger.warning("No complaints matched bulk archive filters")
            return

        for year in range(start_year, end_year + 1):
            year_df = complaints_df.loc[complaints_df["year"] == year].copy()
            if year_df.empty:
                continue
            save_csv(year_df.drop(columns=["narrative"], errors="ignore"), yearly_dir / f"complaints_{year}.csv")
            self.logger.info("CFPB complaints %d: %d metadata rows", year, len(year_df))

        narrative_index_rows = self._write_bulk_narrative_samples(
            complaints_df,
            narratives_dir=narratives_dir,
            sample_per_year=sample_per_year,
        )
        if narrative_index_rows:
            save_csv(
                pd.DataFrame(narrative_index_rows).drop_duplicates(subset=["complaint_id"]),
                self._raw_dir / "complaint_narratives_index.csv",
            )

    async def transform(self) -> None:
        import shutil

        yearly_dir = self._raw_dir / "complaints_by_year"
        yearly_files = sorted(yearly_dir.glob("complaints_*.csv"))
        if not yearly_files:
            self.logger.warning("No raw complaint data found")
            return

        frames = [pd.read_csv(path, low_memory=False) for path in yearly_files]
        df = pd.concat(frames, ignore_index=True).drop_duplicates(subset=["complaint_id"])
        df["date_received"] = pd.to_datetime(df["date_received"], errors="coerce")
        df = df.sort_values(["date_received", "complaint_id"], ascending=[True, True])
        save_csv(df, self._processed_dir / "cfpb_complaints_mortgage.csv")

        yearly_counts = (
            df.assign(year=df["date_received"].dt.year)
            .groupby(["year", "sub_product"], dropna=False)
            .size()
            .reset_index(name="count")
            .sort_values(["year", "count"], ascending=[True, False])
        )
        save_csv(yearly_counts, self._processed_dir / "complaints_by_year.csv")

        if "issue" in df.columns and "company" in df.columns:
            patterns = (
                df.groupby(["issue", "sub_issue", "company", "company_response"])
                .size()
                .reset_index(name="count")
                .sort_values("count", ascending=False)
            )
            save_csv(patterns, self._processed_dir / "complaint_patterns.csv")

        narratives_src = self._raw_dir / "complaint_narratives"
        narratives_dst = self._processed_dir / "complaint_narratives"
        if narratives_src.exists():
            for json_path in narratives_src.rglob("*.json"):
                dst_path = narratives_dst / json_path.relative_to(narratives_src)
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(json_path, dst_path)

        narrative_index = self._raw_dir / "complaint_narratives_index.csv"
        if narrative_index.exists():
            save_csv(pd.read_csv(narrative_index, low_memory=False), self._processed_dir / narrative_index.name)

    async def _fetch_year_complaints(
        self,
        http: HttpClient,
        *,
        product: str,
        state: str,
        year: int,
        limit: int,
    ) -> list[dict]:
        rows: list[dict] = []
        from_pos = 0
        date_min, date_max = self._year_window(year)

        while True:
            params = {
                "product": product,
                "state": state,
                "size": limit,
                "from": from_pos,
                "sort": "created_date_desc",
                "format": "json",
                "date_received_min": date_min,
                "date_received_max": date_max,
            }
            try:
                data = await http.get_json(CFPB_API, params=params)
            except Exception as exc:
                self.logger.warning("CFPB complaints year %d offset %d: %s", year, from_pos, exc)
                break

            hits = data.get("hits", {}).get("hits", [])
            if not hits:
                break

            rows.extend(self._complaint_row(hit.get("_source", {}), year) for hit in hits)
            from_pos += len(hits)
            if len(hits) < limit:
                break
        return rows

    def _filter_complaints_from_bulk_archive(
        self,
        archive_path: Path,
        *,
        product: str,
        state: str,
        start_year: int,
        end_year: int,
    ) -> pd.DataFrame:
        chunksize = int(self.skill_cfg.get("bulk_chunksize", 250_000))
        header_df = pd.read_csv(archive_path, compression="zip", nrows=0, low_memory=False)
        normalized_header = {self._normalize_bulk_name(col): col for col in header_df.columns}
        selected_columns = self._resolve_bulk_columns(normalized_header)
        usecols = list(dict.fromkeys(selected_columns.values()))
        frames: list[pd.DataFrame] = []

        for chunk in pd.read_csv(
            archive_path,
            compression="zip",
            usecols=usecols,
            chunksize=chunksize,
            dtype=str,
            low_memory=False,
        ):
            renamed = chunk.rename(columns={orig: canon for canon, orig in selected_columns.items()})
            for canon in ("sub_product", "sub_issue", "company_response", "timely", "consumer_disputed", "narrative"):
                if canon not in renamed.columns:
                    renamed[canon] = ""

            renamed["product"] = renamed["product"].fillna("").astype(str).str.strip()
            renamed["state"] = renamed["state"].fillna("").astype(str).str.strip()
            renamed["date_received"] = pd.to_datetime(renamed["date_received"], errors="coerce")

            filtered = renamed.loc[
                (renamed["product"].str.casefold() == str(product).casefold())
                & (renamed["state"].str.casefold() == str(state).casefold())
                & renamed["date_received"].notna()
            ].copy()
            if filtered.empty:
                continue

            filtered["year"] = filtered["date_received"].dt.year
            filtered = filtered.loc[filtered["year"].between(start_year, end_year)]
            if filtered.empty:
                continue

            filtered["date_received"] = filtered["date_received"].dt.strftime("%Y-%m-%d")
            filtered["has_narrative"] = filtered["narrative"].fillna("").astype(str).str.strip().ne("")
            frames.append(
                filtered[
                    [
                        "complaint_id",
                        "date_received",
                        "year",
                        "product",
                        "sub_product",
                        "issue",
                        "sub_issue",
                        "company",
                        "state",
                        "company_response",
                        "timely",
                        "consumer_disputed",
                        "narrative",
                        "has_narrative",
                    ]
                ]
            )

        if not frames:
            return pd.DataFrame()
        combined = pd.concat(frames, ignore_index=True)
        combined = combined.drop_duplicates(subset=["complaint_id"]).sort_values(["date_received", "complaint_id"])
        return combined

    def _resolve_bulk_columns(self, normalized_header: dict[str, str]) -> dict[str, str]:
        aliases = {
            "complaint_id": ["complaint_id"],
            "date_received": ["date_received"],
            "product": ["product"],
            "sub_product": ["sub_product"],
            "issue": ["issue"],
            "sub_issue": ["sub_issue"],
            "company": ["company"],
            "state": ["state"],
            "company_response": ["company_response_to_consumer", "company_response"],
            "timely": ["timely_response", "timely"],
            "consumer_disputed": ["consumer_disputed"],
            "narrative": ["consumer_complaint_narrative", "complaint_what_happened"],
        }
        resolved: dict[str, str] = {}
        missing: list[str] = []
        for canon, options in aliases.items():
            for option in options:
                if option in normalized_header:
                    resolved[canon] = normalized_header[option]
                    break
            else:
                if canon in {"complaint_id", "date_received", "product", "issue", "company", "state"}:
                    missing.append(canon)
        if missing:
            raise KeyError(f"Missing required complaint columns in bulk archive: {missing}")
        return resolved

    def _write_bulk_narrative_samples(
        self,
        complaints_df: pd.DataFrame,
        *,
        narratives_dir: Path,
        sample_per_year: int,
    ) -> list[dict]:
        narrative_source = complaints_df.loc[complaints_df["has_narrative"]].copy()
        if narrative_source.empty or sample_per_year <= 0:
            return []

        index_rows: list[dict] = []
        for year, year_df in narrative_source.groupby("year"):
            allocations = self._narrative_allocations(year_df, sample_per_year)
            selected_indices: set[int] = set()
            sampled_frames: list[pd.DataFrame] = []

            year_labeled = year_df.assign(
                sample_label=year_df["sub_product"].fillna("Unknown").replace("", "Unknown")
            )
            for label, target in allocations.items():
                group = year_labeled.loc[year_labeled["sample_label"] == label]
                if group.empty:
                    continue
                sample_n = min(target, len(group))
                sampled = group.sample(n=sample_n, random_state=int(year))
                sampled_frames.append(sampled)
                selected_indices.update(sampled.index.tolist())

            sampled_total = sum(len(frame) for frame in sampled_frames)
            remaining_needed = max(sample_per_year - sampled_total, 0)
            if remaining_needed:
                remaining_pool = year_labeled.drop(index=list(selected_indices), errors="ignore")
                if not remaining_pool.empty:
                    sampled_frames.append(
                        remaining_pool.sample(n=min(remaining_needed, len(remaining_pool)), random_state=int(year) + 17)
                    )

            if not sampled_frames:
                continue

            year_dir = narratives_dir / str(int(year))
            for _, row in pd.concat(sampled_frames, ignore_index=True).drop_duplicates(subset=["complaint_id"]).iterrows():
                complaint_id = str(row["complaint_id"]).strip()
                if not complaint_id:
                    continue
                payload = {
                    "complaint_id": complaint_id,
                    "date_received": row["date_received"],
                    "year": int(row["year"]),
                    "product": row["product"],
                    "sub_product": row["sub_product"],
                    "issue": row["issue"],
                    "sub_issue": row["sub_issue"],
                    "company": row["company"],
                    "state": row["state"],
                    "company_response": row["company_response"],
                    "timely": row["timely"],
                    "consumer_disputed": row["consumer_disputed"],
                    "narrative": row["narrative"],
                    "source": "CFPB complaints bulk CSV",
                }
                save_text(json.dumps(payload, indent=2, ensure_ascii=True, sort_keys=True), year_dir / f"{complaint_id}.json")
                index_rows.append({
                    "complaint_id": complaint_id,
                    "year": int(row["year"]),
                    "sub_product": row["sub_product"],
                    "company": row["company"],
                    "date_received": row["date_received"],
                    "path": str(year_dir / f"{complaint_id}.json"),
                })
        return index_rows

    def _normalize_bulk_name(self, value: str) -> str:
        return re.sub(r"[^a-z0-9]+", "_", str(value).strip().lower()).strip("_")

    async def _fetch_year_narratives(
        self,
        http: HttpClient,
        *,
        product: str,
        state: str,
        year: int,
        limit: int,
        allocations: dict[str, int],
        narratives_root: Path,
        narrative_index_rows: list[dict],
    ) -> int:
        year_dir = narratives_root / str(year)
        saved_ids = {path.stem for path in year_dir.glob("*.json")}
        saved_total = 0

        for sub_product, target in allocations.items():
            saved_total += await self._fetch_narrative_batch(
                http,
                product=product,
                state=state,
                year=year,
                limit=limit,
                target_count=target,
                sub_product=sub_product,
                saved_ids=saved_ids,
                year_dir=year_dir,
                narrative_index_rows=narrative_index_rows,
            )

        remaining = max(sum(allocations.values()) - saved_total, 0)
        if remaining:
            saved_total += await self._fetch_narrative_batch(
                http,
                product=product,
                state=state,
                year=year,
                limit=limit,
                target_count=remaining,
                sub_product=None,
                saved_ids=saved_ids,
                year_dir=year_dir,
                narrative_index_rows=narrative_index_rows,
            )
        return saved_total

    async def _fetch_narrative_batch(
        self,
        http: HttpClient,
        *,
        product: str,
        state: str,
        year: int,
        limit: int,
        target_count: int,
        sub_product: str | None,
        saved_ids: set[str],
        year_dir: Path,
        narrative_index_rows: list[dict],
    ) -> int:
        if target_count <= 0:
            return 0

        saved = 0
        from_pos = 0
        date_min, date_max = self._year_window(year)
        page_size = min(limit, max(target_count * 2, 100))

        while saved < target_count:
            params = {
                "product": product,
                "state": state,
                "has_narrative": "true",
                "size": page_size,
                "from": from_pos,
                "sort": "created_date_desc",
                "format": "json",
                "date_received_min": date_min,
                "date_received_max": date_max,
            }
            if sub_product:
                params["sub_product"] = sub_product

            try:
                data = await http.get_json(CFPB_API, params=params)
            except Exception as exc:
                self.logger.warning("CFPB narratives %d %s offset %d: %s", year, sub_product or "*", from_pos, exc)
                break

            hits = data.get("hits", {}).get("hits", [])
            if not hits:
                break

            for hit in hits:
                src = hit.get("_source", {})
                complaint = self._complaint_row(src, year)
                complaint_id = complaint["complaint_id"]
                narrative = str(src.get("complaint_what_happened") or "").strip()
                if not complaint_id or complaint_id in saved_ids or not narrative:
                    continue

                save_text(self._serialize_complaint_record(src), year_dir / f"{complaint_id}.json")
                saved_ids.add(complaint_id)
                saved += 1
                narrative_index_rows.append({
                    "complaint_id": complaint_id,
                    "year": year,
                    "sub_product": complaint["sub_product"],
                    "company": complaint["company"],
                    "date_received": complaint["date_received"],
                    "path": str(year_dir / f"{complaint_id}.json"),
                })
                if saved >= target_count:
                    break

            from_pos += len(hits)
            if len(hits) < page_size:
                break
        return saved

    def _complaint_row(self, src: dict, fallback_year: int) -> dict:
        date_received = str(src.get("date_received") or "")
        year = int(date_received[:4]) if len(date_received) >= 4 and date_received[:4].isdigit() else fallback_year
        return {
            "complaint_id": str(src.get("complaint_id") or "").strip(),
            "date_received": date_received,
            "year": year,
            "product": self._clean_text(src.get("product"), fallback=""),
            "sub_product": self._clean_text(src.get("sub_product")),
            "issue": self._clean_text(src.get("issue")),
            "sub_issue": self._clean_text(src.get("sub_issue")),
            "company": self._clean_text(src.get("company")),
            "state": self._clean_text(src.get("state"), fallback=""),
            "company_response": self._clean_text(src.get("company_response")),
            "timely": self._clean_text(src.get("timely")),
            "consumer_disputed": self._clean_text(src.get("consumer_disputed")),
        }

    def _narrative_allocations(self, df: pd.DataFrame, sample_per_year: int) -> dict[str, int]:
        if sample_per_year <= 0 or df.empty or "sub_product" not in df.columns:
            return {}

        counts = (
            df["sub_product"]
            .fillna("Unknown")
            .replace("", "Unknown")
            .value_counts()
            .to_dict()
        )
        total = sum(int(count) for count in counts.values())
        if total <= 0:
            return {}

        shares: dict[str, int] = {}
        remainders: list[tuple[str, float]] = []
        allocated = 0
        for label, count in counts.items():
            exact = sample_per_year * (int(count) / total)
            whole = int(exact)
            shares[label] = whole
            allocated += whole
            remainders.append((label, exact - whole))

        for label, _ in sorted(remainders, key=lambda item: (-item[1], item[0])):
            if allocated >= sample_per_year:
                break
            shares[label] += 1
            allocated += 1

        return {label: count for label, count in shares.items() if count > 0}

    def _serialize_complaint_record(self, src: dict) -> str:
        return json.dumps(src, indent=2, ensure_ascii=True, sort_keys=True)

    def _year_window(self, year: int) -> tuple[str, str]:
        return (f"{year}-01-01", f"{year}-12-31")

    def _clean_text(self, value: object, *, fallback: str = "Unknown") -> str:
        if value is None or pd.isna(value):
            return fallback
        text = str(value).strip()
        return text or fallback


_CFPB_LISTING_ARTICLE_RE = re.compile(
    r'<article[^>]*class="o-post-preview[^"]*"[^>]*>(.*?)</article>',
    re.DOTALL,
)
_CFPB_LISTING_FIELDS_RE = re.compile(
    r'<time[^>]*datetime="(?P<date>[^"]+)"[^>]*>.*?'
    r'<a href="/enforcement/actions/(?P<slug>[^/"]+)/">(?P<title>[^<]+)</a>'
    r'(?:.*?<div class="o-post-preview__description"[^>]*>\s*(?P<desc>[^<]+))?',
    re.DOTALL,
)


def _cfpb_extract_body(html: str) -> tuple[str, str]:
    main_match = re.search(r'<main[^>]*>(.*?)</main>', html, re.DOTALL)
    if not main_match:
        return "", ""
    main = re.sub(r'<script.*?</script>', '', main_match.group(1), flags=re.DOTALL)

    h1 = re.search(r'<h1[^>]*>(.*?)</h1>(.*)', main, re.DOTALL)
    if not h1:
        return "", ""
    title = re.sub(r'<[^>]+>', '', h1.group(1)).strip()
    rest = h1.group(2)

    for tag in ('aside', 'nav', 'footer'):
        rest = re.sub(rf'<{tag}[^>]*>.*?</{tag}>', '', rest, flags=re.DOTALL)
    rest = re.sub(r'</p>\s*<p[^>]*>', '\n\n', rest, flags=re.IGNORECASE)
    rest = re.sub(r'<br\s*/?>', '\n', rest, flags=re.IGNORECASE)
    text = _SEC_TAG_STRIP_RE.sub(' ', rest)
    text = (
        text.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&quot;', '"')
        .replace('&#039;', "'").replace('&rsquo;', "'").replace('&lsquo;', "'")
        .replace('&ldquo;', '"').replace('&rdquo;', '"')
    )
    text = _SEC_WS_RE.sub(' ', text)
    text = _SEC_MULTI_NL_RE.sub('\n\n', text).strip()
    text = re.split(r'Page last modified', text, maxsplit=1)[0].strip()
    return title, text


class CFPBEnforcementSkill(_HousingMortgageSkill):
    skill_id = "s11_cfpb_enforcement"
    description = "CFPB enforcement cases against banks and mortgage lenders"
    priority = "P1"
    data_domain = "behavior"
    output_slug = "cfpb_enforcement"

    async def fetch(self) -> None:
        start_year = int(self.skill_cfg.get("start_year", 2015))
        end_year = int(self.skill_cfg.get("end_year", 2026))
        max_pages = int(self.skill_cfg.get("max_pages", 25))

        details_dir = self._raw_dir / "cfpb_case_details"
        details_dir.mkdir(parents=True, exist_ok=True)

        listings: dict[str, dict] = {}
        consecutive_empty = 0
        async with HttpClient() as http:
            for page in range(1, max_pages + 1):
                url = f"{CFPB_ENFORCEMENT_URL}?page={page}" if page > 1 else CFPB_ENFORCEMENT_URL
                try:
                    html = await http.get_text(url, headers={"User-Agent": "banking analysis research@example.org"})
                except Exception as exc:
                    self.logger.warning("CFPB list page %d: %s", page, exc)
                    break

                new_this_page = 0
                for art in _CFPB_LISTING_ARTICLE_RE.finditer(html):
                    fields = _CFPB_LISTING_FIELDS_RE.search(art.group(1))
                    if not fields:
                        continue
                    slug = fields.group("slug")
                    if slug in listings:
                        continue
                    date_str = fields.group("date")
                    year = int(date_str[:4]) if len(date_str) >= 4 and date_str[:4].isdigit() else 0
                    if year and (year < start_year or year > end_year):
                        continue
                    listings[slug] = {
                        "slug": slug,
                        "date": date_str,
                        "year": year,
                        "title": fields.group("title").strip(),
                        "description": (fields.group("desc") or "").strip(),
                        "url": f"https://www.consumerfinance.gov/enforcement/actions/{slug}/",
                    }
                    new_this_page += 1

                self.logger.info("CFPB page %d: %d new (total %d)", page, new_this_page, len(listings))
                if new_this_page == 0:
                    consecutive_empty += 1
                    if consecutive_empty >= 2:
                        break
                else:
                    consecutive_empty = 0

            index_df = pd.DataFrame(sorted(listings.values(), key=lambda r: r["date"], reverse=True))
            if not index_df.empty:
                index_df.to_csv(self._raw_dir / "cfpb_cases_raw.csv", index=False)

            missing = 0
            for entry in index_df.to_dict("records") if not index_df.empty else []:
                slug = entry["slug"]
                md_path = details_dir / f"{slug}.md"
                if md_path.exists() and md_path.stat().st_size > 0:
                    continue
                try:
                    html = await http.get_text(entry["url"], headers={"User-Agent": "banking analysis research@example.org"})
                except Exception as exc:
                    self.logger.warning("CFPB case fetch %s: %s", slug, exc)
                    missing += 1
                    continue

                title, body = _cfpb_extract_body(html)
                if not body:
                    missing += 1
                    continue
                header = (
                    f"# {title or entry['title']}\n\n"
                    f"- Slug: `{slug}`\n"
                    f"- Date filed: {entry['date']}\n"
                    f"- Source: {entry['url']}\n\n---\n\n"
                )
                save_text(header + body, md_path)

            self.logger.info("CFPB total %d listings, %d missing details", len(listings), missing)

    async def transform(self) -> None:
        import shutil

        docs_dir = self._processed_dir / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        raw = self._raw_dir / "cfpb_cases_raw.csv"
        if raw.exists():
            df = pd.read_csv(raw)
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            save_csv(df, self._processed_dir / "cfpb_cases.csv")
        for md in (self._raw_dir / "cfpb_case_details").glob("*.md"):
            shutil.copy(md, docs_dir / md.name)


SEC_LR_LIST_URL = "https://www.sec.gov/enforcement-litigation/litigation-releases"
_SEC_LR_ROW_RE = re.compile(
    r'datetime="(?P<date>[^"]+)"[^>]*>[^<]+</time>'
    r'.*?'
    r"href='(?P<href>/enforcement-litigation/litigation-releases/lr-(?P<num>[0-9]+))'>"
    r'(?P<title>[^<]+)</a>',
    re.DOTALL,
)
_SEC_LR_BODY_RE = re.compile(
    r'<div class="clearfix text-formatted usa-prose field[^"]*"[^>]*>(?P<body>.*?)</div>\s*</div>',
    re.DOTALL,
)
_SEC_TAG_STRIP_RE = re.compile(r'<[^>]+>')
_SEC_WS_RE = re.compile(r'[ \t]+')
_SEC_MULTI_NL_RE = re.compile(r'\n{3,}')


def _sec_extract_body(html: str) -> str:
    m = _SEC_LR_BODY_RE.search(html)
    if not m:
        return ""
    body = m.group("body")
    body = re.sub(r'</p>\s*<p[^>]*>', '\n\n', body, flags=re.IGNORECASE)
    body = re.sub(r'<br\s*/?>', '\n', body, flags=re.IGNORECASE)
    text = _SEC_TAG_STRIP_RE.sub(' ', body)
    text = (
        text.replace('&nbsp;', ' ')
        .replace('&amp;', '&')
        .replace('&quot;', '"')
        .replace('&#039;', "'")
        .replace('&rsquo;', "'")
        .replace('&lsquo;', "'")
        .replace('&ldquo;', '"')
        .replace('&rdquo;', '"')
    )
    text = _SEC_WS_RE.sub(' ', text)
    text = _SEC_MULTI_NL_RE.sub('\n\n', text).strip()
    return text


class SECEnforcementSkill(_HousingMortgageSkill):
    skill_id = "s12_sec_enforcement"
    description = "SEC Litigation Releases on financial fraud"
    priority = "P1"
    data_domain = "behavior"
    output_slug = "sec_enforcement"

    async def fetch(self) -> None:
        start_year = int(self.skill_cfg.get("start_year", 2015))
        end_year = int(self.skill_cfg.get("end_year", 2025))
        max_pages_per_year = int(self.skill_cfg.get("max_pages_per_year", 10))

        details_dir = self._raw_dir / "sec_case_details"
        details_dir.mkdir(parents=True, exist_ok=True)

        listings: dict[str, dict] = {}
        async with HttpClient() as http:
            for year in range(start_year, end_year + 1):
                for page in range(max_pages_per_year):
                    url = f"{SEC_LR_LIST_URL}?year={year}&page={page}"
                    try:
                        html = await http.get_text(url, headers=SEC_HEADERS)
                    except Exception as exc:
                        self.logger.warning("SEC LR list %d p%d: %s", year, page, exc)
                        break

                    matches = list(_SEC_LR_ROW_RE.finditer(html))
                    if not matches:
                        break
                    for m in matches:
                        lr_id = f"lr-{m.group('num')}"
                        if lr_id in listings:
                            continue
                        listings[lr_id] = {
                            "lr_id": lr_id,
                            "lr_num": int(m.group("num")),
                            "date": m.group("date"),
                            "year": year,
                            "title": m.group("title").strip(),
                            "url": "https://www.sec.gov" + m.group("href"),
                        }
                    self.logger.info("SEC LR %d page %d: %d rows (total %d)", year, page, len(matches), len(listings))

            index_df = pd.DataFrame(sorted(listings.values(), key=lambda r: r["lr_num"]))
            if not index_df.empty:
                index_df.to_csv(self._raw_dir / "sec_litigation_raw.csv", index=False)

            missing = 0
            for entry in index_df.to_dict("records") if not index_df.empty else []:
                lr_id = entry["lr_id"]
                md_path = details_dir / f"{lr_id}.md"
                if md_path.exists() and md_path.stat().st_size > 0:
                    continue
                try:
                    html = await http.get_text(entry["url"], headers=SEC_HEADERS)
                except Exception as exc:
                    self.logger.warning("SEC LR fetch %s: %s", lr_id, exc)
                    missing += 1
                    continue

                body = _sec_extract_body(html)
                if not body:
                    missing += 1
                    continue
                header = (
                    f"# {entry['title']}\n\n"
                    f"- Release: **{lr_id.upper()}**\n"
                    f"- Date: {entry['date']}\n"
                    f"- Source: {entry['url']}\n\n---\n\n"
                )
                save_text(header + body, md_path)

            self.logger.info("SEC LR total %d listings, %d missing details", len(listings), missing)

    async def transform(self) -> None:
        import shutil

        docs_dir = self._processed_dir / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        raw = self._raw_dir / "sec_litigation_raw.csv"
        if raw.exists():
            df = pd.read_csv(raw)
            df["date"] = pd.to_datetime(df["date"], errors="coerce")
            save_csv(df, self._processed_dir / "sec_litigation.csv")
        for md in (self._raw_dir / "sec_case_details").glob("*.md"):
            shutil.copy(md, docs_dir / md.name)


class CommunityDemographicsSkill(_HousingMortgageSkill):
    skill_id = "s13_community_demographics"
    description = "Census ACS 5-Year: tract-level income/poverty/race/housing/employment"
    priority = "P1"
    data_domain = "behavior"
    output_slug = "communities"

    async def fetch(self) -> None:
        state_fips = self.skill_cfg.get("state_fips", "36")
        acs_year = self.skill_cfg.get("acs_year", 2023)
        api_key = self.cfg.api_keys.get("census", "")
        acs_vars: dict[str, list[str]] = self.skill_cfg.get("acs_variables", {})
        all_vars = ["NAME"]
        for group in acs_vars.values():
            all_vars.extend(group)

        existing = Path(__file__).parents[4] / "home_mortgate" / "Database" / "ext_acs_tract.csv"
        if existing.exists():
            import shutil

            shutil.copy(existing, self._raw_dir / "acs_tract_existing.csv")
            self.logger.info("Found existing ACS tract data in home_mortgate")

        url = f"{CENSUS_BASE}/{acs_year}/acs/acs5"
        var_batches = [all_vars[i:i + 45] for i in range(0, len(all_vars), 45)]
        merged_df: pd.DataFrame | None = None

        async with HttpClient() as http:
            for index, var_batch in enumerate(var_batches):
                params: dict[str, str] = {
                    "get": ",".join(var_batch),
                    "for": "tract:*",
                    "in": f"state:{state_fips}",
                }
                if api_key and not api_key.startswith("${"):
                    params["key"] = api_key
                try:
                    data = await http.get_json(url, params=params)
                    if not data or len(data) < 2:
                        continue
                    headers = data[0]
                    rows = data[1:]
                    df = pd.DataFrame(rows, columns=headers)
                    if {"state", "county", "tract"}.issubset(df.columns):
                        df["census_tract_id"] = (
                            df["state"].str.zfill(2)
                            + df["county"].str.zfill(3)
                            + df["tract"].str.zfill(6)
                        )
                    if merged_df is None:
                        merged_df = df
                    else:
                        merged_df = merged_df.merge(
                            df.drop(columns=[col for col in ["NAME"] if col in df.columns]),
                            on=[col for col in ["census_tract_id", "state", "county", "tract"] if col in merged_df.columns],
                            how="outer",
                        )
                    self.logger.info("Batch %d: %d tracts fetched", index + 1, len(rows))
                except Exception as exc:
                    self.logger.warning("ACS batch %d failed: %s", index + 1, exc)

        if merged_df is not None:
            merged_df.to_csv(self._raw_dir / "acs_tract_raw.csv", index=False)

    async def transform(self) -> None:
        raw = self._raw_dir / "acs_tract_raw.csv"
        existing = self._raw_dir / "acs_tract_existing.csv"
        source = raw if raw.exists() else existing
        if not source.exists():
            self.logger.warning("No ACS data found")
            return

        var_labels = {
            "B01003_001E": "total_population",
            "B19013_001E": "median_hh_income",
            "B19301_001E": "per_capita_income",
            "B17001_002E": "below_poverty",
            "B17001_001E": "poverty_universe",
            "B15003_022E": "edu_bachelors",
            "B15003_023E": "edu_masters",
            "B15003_024E": "edu_professional",
            "B15003_025E": "edu_doctorate",
            "B15003_001E": "edu_universe",
            "B02001_002E": "race_white",
            "B02001_003E": "race_black",
            "B02001_004E": "race_native",
            "B02001_005E": "race_asian",
            "B02001_001E": "race_total",
            "B25003_001E": "housing_total",
            "B25003_002E": "housing_owner_occ",
            "B25003_003E": "housing_renter_occ",
            "B25077_001E": "median_home_value",
            "B25064_001E": "median_gross_rent",
            "B23025_004E": "employed",
            "B23025_005E": "unemployed",
            "B23025_002E": "labor_force",
        }

        df = pd.read_csv(source, low_memory=False)
        df = df.rename(columns={key: value for key, value in var_labels.items() if key in df.columns})

        for col in var_labels.values():
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce")
                df.loc[df[col] < -100000, col] = None

        if {"below_poverty", "poverty_universe"}.issubset(df.columns):
            df["poverty_rate"] = df["below_poverty"] / df["poverty_universe"].replace(0, None)
        if {"unemployed", "labor_force"}.issubset(df.columns):
            df["unemployment_rate"] = df["unemployed"] / df["labor_force"].replace(0, None)

        save_csv(df, self._processed_dir / "community_profiles.csv")
        if {"poverty_rate", "median_hh_income"}.issubset(df.columns):
            vulnerable = df[(df["poverty_rate"] > 0.20) | (df["median_hh_income"] < 30000)].copy()
            save_csv(vulnerable, self._processed_dir / "vulnerable_communities.csv")


class CRAFairLendingSkill(_HousingMortgageSkill):
    skill_id = "s14_cra_fair_lending"
    description = "CRA ratings + HMDA fair lending analysis + DOJ settlements"
    priority = "P2"
    data_domain = "behavior"
    output_slug = "fair_lending"

    async def fetch(self) -> None:
        (self._raw_dir / "doj_settlements").mkdir(parents=True, exist_ok=True)

        async with CrawlClient() as crawl:
            doj_md_path = self._raw_dir / "doj_fair_lending.md"
            if not doj_md_path.exists():
                md = await crawl.crawl_markdown(DOJ_FAIR_LENDING_URL)
                if md:
                    save_text(md, doj_md_path)

            cra_schema = {
                "baseSelector": "table tr",
                "fields": [
                    {"name": "institution", "type": "text", "selector": "td:nth-child(1)"},
                    {"name": "state", "type": "text", "selector": "td:nth-child(2)"},
                    {"name": "rating", "type": "text", "selector": "td:nth-child(3)"},
                    {"name": "exam_date", "type": "text", "selector": "td:nth-child(4)"},
                ],
            }
            cra_rows = await crawl.crawl_css(FFIEC_CRA_URL, cra_schema)
            if cra_rows:
                pd.DataFrame(cra_rows).to_csv(self._raw_dir / "cra_ratings_raw.csv", index=False)

        hmda_year = self.skill_cfg.get("hmda_year", 2023)
        async with HttpClient() as http:
            for race_group in ["White", "Black or African American", "Asian", "Hispanic or Latino"]:
                try:
                    params = {
                        "years": str(hmda_year),
                        "states": "NY",
                        "actions_taken": "1,3",
                        "derived_race": race_group,
                        "loan_types": "1",
                        "loan_purposes": "1",
                    }
                    data = await http.get_json(HMDA_API, params=params)
                    rows = data.get("data", [])
                    if rows:
                        df = pd.DataFrame(rows)
                        df["race_group"] = race_group
                        filename = f"hmda_{race_group.lower().replace(' ', '_')}.csv"
                        df.to_csv(self._raw_dir / filename, index=False)
                except Exception as exc:
                    self.logger.warning("HMDA %s: %s", race_group, exc)

    async def transform(self) -> None:
        import shutil

        docs_dir = self._processed_dir / "docs"
        docs_dir.mkdir(parents=True, exist_ok=True)

        raw_cra = self._raw_dir / "cra_ratings_raw.csv"
        if raw_cra.exists():
            df = pd.read_csv(raw_cra)
            df = df[df["institution"].notna()]
            save_csv(df, self._processed_dir / "cra_ratings.csv")

        doj_md = self._raw_dir / "doj_fair_lending.md"
        if doj_md.exists():
            shutil.copy(doj_md, docs_dir / "doj_fair_lending_overview.md")

        hmda_frames = [pd.read_csv(path) for path in self._raw_dir.glob("hmda_*.csv")]
        if hmda_frames:
            combined = pd.concat(hmda_frames, ignore_index=True)
            save_csv(combined, self._processed_dir / "fair_lending_metrics.csv")


__all__ = [
    "CFPBComplaintsSkill",
    "CFPBEnforcementSkill",
    "CRAFairLendingSkill",
    "CommunityDemographicsSkill",
    "FreddieMacLoansSkill",
    "SECEnforcementSkill",
]
