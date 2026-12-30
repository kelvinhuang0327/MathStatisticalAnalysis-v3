"""Standalone technical-intake adapters for ten resolved BigLotto wave-2 methods."""

from __future__ import annotations

from msa.strategies.b649.wave2 import (
    _ad_cooccurrence_anti_pairs,
    _ad_cooccurrence_conditional,
    _ad_cooccurrence_top_pairs,
    _ad_cooccurrence_transition_pairs,
    _ad_cooccurrence_triplet,
    _ad_graph_bridge_bet,
    _ad_graph_centrality_bet,
    _ad_graph_pagerank_bet,
    _ad_negative_consensus_remove,
    _ad_structural_sum_regression,
)
from msa.strategies.base import BetAdapter, Draw, LotteryType


class BigLottoWave2NeighborAdCooccurrenceAntiPairsAdapter(BetAdapter):
    """Expose the selected A3 anti-pairs method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_neighbor_ad_cooccurrence_anti_pairs"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_cooccurrence_anti_pairs(history)


class BigLottoWave2NeighborAdCooccurrenceConditionalAdapter(BetAdapter):
    """Expose the resolved A5 conditional method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_neighbor_ad_cooccurrence_conditional"
    min_history = 50
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_cooccurrence_conditional(history)


class BigLottoWave2NeighborAdCooccurrenceTopPairsAdapter(BetAdapter):
    """Expose the resolved A1 top-pairs method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_neighbor_ad_cooccurrence_top_pairs"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_cooccurrence_top_pairs(history)


class BigLottoWave2NeighborAdCooccurrenceTransitionPairsAdapter(BetAdapter):
    """Expose the resolved A2 transition-pairs method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_neighbor_ad_cooccurrence_transition_pairs"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_cooccurrence_transition_pairs(history)


class BigLottoWave2NeighborAdCooccurrenceTripletAdapter(BetAdapter):
    """Expose the resolved A4 triplet method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_neighbor_ad_cooccurrence_triplet"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_cooccurrence_triplet(history)


class BigLottoWave2NeighborAdGraphBridgeBetAdapter(BetAdapter):
    """Expose the resolved F2 graph-bridge method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_neighbor_ad_graph_bridge_bet"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_graph_bridge_bet(history)


class BigLottoWave2NeighborAdGraphCentralityBetAdapter(BetAdapter):
    """Expose the resolved F1 graph-centrality method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_neighbor_ad_graph_centrality_bet"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_graph_centrality_bet(history)


class BigLottoWave2NeighborAdGraphPagerankBetAdapter(BetAdapter):
    """Expose the resolved F3 graph-PageRank method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_neighbor_ad_graph_pagerank_bet"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_graph_pagerank_bet(history)


class BigLottoWave2SumRangeAdStructuralSumRegressionAdapter(BetAdapter):
    """Expose the selected B2 sum-regression method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_sum_range_ad_structural_sum_regression"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_structural_sum_regression(history)


class BigLottoWave2SocialAdNegativeConsensusRemoveAdapter(BetAdapter):
    """Expose the selected D3 consensus-removal method as one native BigLotto ticket."""

    strategy_id = "biglotto_wave2_social_ad_negative_consensus_remove"
    min_history = 1
    supported_lottery_types = (LotteryType.BIG_LOTTO,)

    def _predict(
        self,
        history: tuple[Draw, ...],
        lottery_type: LotteryType,
    ) -> tuple[int, ...]:
        return _ad_negative_consensus_remove(history)
