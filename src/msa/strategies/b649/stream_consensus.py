"""The legacy B649 eleven-stream, equal-weight number consensus."""

from collections.abc import Sequence
from dataclasses import dataclass

from msa.strategies.base import (
    BIG_LOTTO_RANGE,
    Draw,
    InvalidOutput,
    NoGroups,
    Numbers,
    Target,
)

MEMBER_NAMES = (
    "b649_new_horizon_minimax_disagreement_r1",
    "biglotto_deviation_2bet",
    "biglotto_social_wisdom_anti_popularity",
    "legacy_biglotto__graph_predictor__cd70713a5709",
    "legacy_biglotto__hpsb_optimizer__cf5cd7d971e8",
    "legacy_biglotto__pure_cold_predict__9e89f2b41add",
    "legacy_biglotto__test_asm__d39a233a4c75",
    "legacy_biglotto__test_ces__78d17c530ab8",
    "legacy_biglotto__test_ecp__c9d5ac6decdd",
    "legacy_biglotto__test_mwsc__ba37643d6a3b",
    "legacy_biglotto__test_tme__f3bb5106dfe3",
)


@dataclass(frozen=True)
class StreamConsensus:
    """Give each member one vote, averaging its vote across its own tickets."""

    @property
    def member_names(self) -> tuple[str, ...]:
        return MEMBER_NAMES

    @property
    def module(self) -> str:
        return "b649.stream_consensus"

    @property
    def groups(self) -> int:
        return 1

    @property
    def min_history(self) -> int:
        from msa.strategies import find

        return max(find("B649", name).min_history for name in MEMBER_NAMES)

    def combine(
        self,
        outputs: Sequence[tuple[Numbers, ...]],
        group_counts: Sequence[int],
    ) -> tuple[Numbers, ...]:
        """Aggregate complete member outputs, preserving the legacy 6/k rule."""
        if len(outputs) != len(MEMBER_NAMES) or len(group_counts) != len(MEMBER_NAMES):
            raise NoGroups(f"共識需要 {len(MEMBER_NAMES)} 個策略的完整結果")

        size = BIG_LOTTO_RANGE.main_number_count
        scores = [0] * BIG_LOTTO_RANGE.main_number_max
        for name, groups, group_count in zip(MEMBER_NAMES, outputs, group_counts, strict=True):
            if group_count < 1 or size % group_count:
                raise InvalidOutput(f"{name}：組數 {group_count} 無法平均分配一票")
            if len(groups) != group_count:
                raise NoGroups(f"{name}：預期 {group_count} 組，只產生 {len(groups)} 組")
            weight = size // group_count
            for group in groups:
                for number in group:
                    if type(number) is not int or not 1 <= number <= len(scores):
                        raise InvalidOutput(f"{name}：號碼不在 B649 範圍內")
                    scores[number - 1] += weight

        ranked = sorted(
            range(1, BIG_LOTTO_RANGE.main_number_max + 1),
            key=lambda number: (-scores[number - 1], number),
        )
        return (tuple(sorted(ranked[:size])),)

    def pick(self, category: str, history: tuple[Draw, ...], target: Target) -> tuple[Numbers, ...]:
        """Direct-call fallback; pick_all resolves members through its shared cache."""
        from msa.strategies import find

        members = tuple(find(category, name) for name in MEMBER_NAMES)
        outputs = tuple(member.method.pick(category, history, target) for member in members)
        return self.combine(outputs, tuple(member.groups for member in members))
