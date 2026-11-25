from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd

from archive.EnvGenerationSkills.skills.datacollect.scripts.base import BaseSkill
from archive.EnvGenerationSkills.skills.datacollect.scripts.http import HttpClient
from archive.EnvGenerationSkills.skills.datacollect.scripts.storage import save_csv

logger = logging.getLogger("datacollect.environment")

FRED_BASE = "https://api.stlouisfed.org/fred/series/observations"


def _load_group(raw_dir: Path, ids: list[str]) -> pd.DataFrame:
    frames = []
    for series_id in ids:
        path = raw_dir / f"{series_id}.csv"
        if path.exists():
            df = pd.read_csv(path, parse_dates=["date"])
            frames.append(df.set_index("date"))
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, axis=1).reset_index()


class _FREDSeriesSkill(BaseSkill):
    scenario_id = "us_mortgage"

    async def _fetch_fred_series(self) -> dict[str, list[str]]:
        cfg = self.skill_cfg
        start = cfg.get("start_date", "2015-01-01")
        end = cfg.get("end_date", "2025-12-31")
        api_key = self.cfg.api_keys.get("fred", "")
        series_groups: dict[str, list[str]] = cfg.get("fred_series", {})
        all_series: list[str] = []
        for group in series_groups.values():
            all_series.extend(group)

        async with HttpClient() as http:
            for series_id in all_series:
                out_path = self._raw_dir / f"{series_id}.csv"
                if out_path.exists():
                    continue
                try:
                    params = {
                        "series_id": series_id,
                        "observation_start": start,
                        "observation_end": end,
                        "file_type": "json",
                    }
                    if api_key and not api_key.startswith("${"):
                        params["api_key"] = api_key
                    data = await http.get_json(FRED_BASE, params=params)
                    observations = data.get("observations", [])
                    df = pd.DataFrame(observations)[["date", "value"]]
                    df.columns = ["date", series_id]
                    df["date"] = pd.to_datetime(df["date"])
                    df[series_id] = pd.to_numeric(df[series_id], errors="coerce")
                    df.to_csv(out_path, index=False)
                    self.logger.info("Fetched %s: %d obs", series_id, len(df))
                except Exception as exc:
                    self.logger.warning("Failed to fetch %s: %s", series_id, exc)
        return series_groups


class MacroEconomicSkill(_FREDSeriesSkill):
    skill_id = "s01_macro_economic"
    description = "FRED: interest rates/GDP/CPI/credit conditions/sentiment/stress + NY state"
    priority = "P0"
    data_domain = "environment"
    output_slug = "macro"

    async def fetch(self) -> None:
        await self._fetch_fred_series()

    async def transform(self) -> None:
        series_groups = self.skill_cfg.get("fred_series", {})
        monthly_ids = (
            series_groups.get("interest_rates", [])
            + series_groups.get("inflation", [])
            + series_groups.get("sentiment", [])
            + series_groups.get("stress", [])
            + series_groups.get("ny_state", [])
        )
        df_monthly = _load_group(self._raw_dir, monthly_ids)
        if not df_monthly.empty:
            save_csv(df_monthly, self._processed_dir / "macro_monthly.csv")

        df_gdp = _load_group(self._raw_dir, series_groups.get("gdp_cycle", []))
        if not df_gdp.empty:
            save_csv(df_gdp, self._processed_dir / "macro_yearly.csv")

        df_credit = _load_group(self._raw_dir, series_groups.get("credit_conditions", []))
        if not df_credit.empty:
            save_csv(df_credit, self._processed_dir / "credit_conditions.csv")


class HousingMarketSkill(_FREDSeriesSkill):
    skill_id = "s02_housing_market"
    description = "FRED+FHFA: housing supply/demand/prices/affordability"
    priority = "P0"
    data_domain = "environment"
    output_slug = "housing"

    async def fetch(self) -> None:
        series_groups = await self._fetch_fred_series()
        _ = series_groups
        fhfa_existing = (
            Path(__file__).parents[4]
            / "home_mortgate"
            / "sourcebucket"
            / "external"
            / "fhfa_hpi_tract.csv"
        )
        if fhfa_existing.exists():
            import shutil

            shutil.copy(fhfa_existing, self._raw_dir / "fhfa_hpi_tract.csv")
            self.logger.info("Reused existing FHFA HPI from home_mortgate")

    async def transform(self) -> None:
        series_groups = self.skill_cfg.get("fred_series", {})
        monthly_ids = (
            series_groups.get("supply_demand", [])
            + series_groups.get("prices", [])
        )
        df_monthly = _load_group(self._raw_dir, monthly_ids)
        if not df_monthly.empty:
            save_csv(df_monthly, self._processed_dir / "housing_market_monthly.csv")

        df_aff = _load_group(self._raw_dir, series_groups.get("affordability", []))
        if not df_aff.empty:
            save_csv(df_aff, self._processed_dir / "housing_affordability.csv")

        fhfa_path = self._raw_dir / "fhfa_hpi_tract.csv"
        if fhfa_path.exists():
            df_hpi = pd.read_csv(fhfa_path, low_memory=False)
            save_csv(df_hpi, self._processed_dir / "hpi_local.csv")


class LaborSocialSkill(_FREDSeriesSkill):
    skill_id = "s03_labor_social"
    description = "FRED+BLS: employment/wages/consumer-debt/inequality/NY-migration"
    priority = "P1"
    data_domain = "environment"
    output_slug = "labor"

    async def fetch(self) -> None:
        await self._fetch_fred_series()

    async def transform(self) -> None:
        series_groups = self.skill_cfg.get("fred_series", {})

        df_labor = _load_group(self._raw_dir, series_groups.get("labor", []))
        if not df_labor.empty:
            save_csv(df_labor, self._processed_dir / "labor_market.csv")

        df_health = _load_group(self._raw_dir, series_groups.get("consumer_health", []))
        if not df_health.empty:
            save_csv(df_health, self._processed_dir / "consumer_financial_health.csv")

        df_ineq = _load_group(self._raw_dir, series_groups.get("inequality", []))
        if not df_ineq.empty:
            save_csv(df_ineq, self._processed_dir / "inequality_metrics.csv")


__all__ = [
    "LaborSocialSkill",
    "HousingMarketSkill",
    "MacroEconomicSkill",
]
