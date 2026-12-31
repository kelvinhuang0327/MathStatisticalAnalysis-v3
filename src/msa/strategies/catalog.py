"""策略登記表：每個基本策略的名稱與執行方式。新增策略就在這裡加一行。

- 名稱沿用舊系統。結構版（_layout）、期序修正版（__source_order_v1）與最佳排法版（__best_layout_v1）由名稱結尾決定；最後一種只適用於 PRESERVE_NUMBERS。
- 這裡只說明「怎麼算」。哪些策略啟用中，以資料庫為準；新增的策略另外列在 ADDED。
"""

from msa.strategies.b649.stream_consensus import StreamConsensus
from msa.strategies.methods import Adapter, Fixed, Formula, Method, Seeded, Source

ENTRIES: dict[str, dict[str, Method]] = {
    "B649": {
        "b649_11_stream_equal_weight_number_consensus_v1": StreamConsensus(),
        "b649_new_horizon_minimax_disagreement_r1": Adapter(
            "b649.horizon_minimax:BigLottoHorizonMinimaxDisagreementAdapter"
        ),
        "biglotto__3bet_optimizer__2835d6cb20c5__rank_successor": Adapter(
            "b649.unified_portfolio_successors:BigLottoThreeBetOptimizerSuccessorAdapter"
        ),
        "biglotto__test_4bet_dcb__3c7e3e661ad8__rank_successor": Adapter(
            "b649.dcb_rank_successor:BigLottoTestFourBetDcbSuccessorAdapter"
        ),
        "biglotto__test_cluster_cover__5b43959e7c55__rank_successor": Adapter(
            "b649.unified_portfolio_successors:BigLottoClusterCoverSuccessorAdapter"
        ),
        "biglotto__test_ecp__c9d5ac6decdd__rank_successor": Adapter(
            "b649.unified_portfolio_successors:BigLottoTestEcpSuccessorAdapter"
        ),
        "biglotto_deviation_2bet": Adapter("b649.selected:BigLottoDeviation2BetAdapter"),
        "biglotto_deviation_2bet_bet2": Adapter("b649.selected:BigLottoDeviation2BetBet2Adapter"),
        "biglotto_p0_2bet_bet1": Adapter("b649.selected:BigLottoP02BetBet1Adapter"),
        "biglotto_p0_2bet_bet2": Adapter("b649.selected:BigLottoP02BetBet2Adapter"),
        "biglotto_social_wisdom_anti_popularity": Adapter(
            "b649.selected:BigLottoSocialWisdomAntiPopularityAdapter"
        ),
        "biglotto_wave2_neighbor_ad_cooccurrence_anti_pairs": Adapter(
            "b649.wave2_intake:BigLottoWave2NeighborAdCooccurrenceAntiPairsAdapter"
        ),
        "biglotto_wave2_neighbor_ad_cooccurrence_conditional": Adapter(
            "b649.wave2_intake:BigLottoWave2NeighborAdCooccurrenceConditionalAdapter"
        ),
        "biglotto_wave2_neighbor_ad_cooccurrence_top_pairs": Adapter(
            "b649.wave2_intake:BigLottoWave2NeighborAdCooccurrenceTopPairsAdapter"
        ),
        "biglotto_wave2_neighbor_ad_cooccurrence_transition_pairs": Adapter(
            "b649.wave2_intake:BigLottoWave2NeighborAdCooccurrenceTransitionPairsAdapter"
        ),
        "biglotto_wave2_neighbor_ad_cooccurrence_triplet": Adapter(
            "b649.wave2_intake:BigLottoWave2NeighborAdCooccurrenceTripletAdapter"
        ),
        "biglotto_wave2_neighbor_ad_graph_bridge_bet": Adapter(
            "b649.wave2_intake:BigLottoWave2NeighborAdGraphBridgeBetAdapter"
        ),
        "biglotto_wave2_neighbor_ad_graph_centrality_bet": Adapter(
            "b649.wave2_intake:BigLottoWave2NeighborAdGraphCentralityBetAdapter"
        ),
        "biglotto_wave2_neighbor_ad_graph_pagerank_bet": Adapter(
            "b649.wave2_intake:BigLottoWave2NeighborAdGraphPagerankBetAdapter"
        ),
        "biglotto_wave2_social_ad_negative_consensus_remove": Adapter(
            "b649.wave2_intake:BigLottoWave2SocialAdNegativeConsensusRemoveAdapter"
        ),
        "biglotto_wave2_sum_range_ad_structural_sum_regression": Adapter(
            "b649.wave2_intake:BigLottoWave2SumRangeAdStructuralSumRegressionAdapter"
        ),
        "biglotto_zone_split_3bet_bet1": Adapter("b649.selected:BigLottoZoneSplit3BetBet1Adapter"),
        "biglotto_zone_split_3bet_bet2": Adapter("b649.selected:BigLottoZoneSplit3BetBet2Adapter"),
        "biglotto_zone_split_3bet_bet3": Adapter("b649.selected:BigLottoZoneSplit3BetBet3Adapter"),
        "legacy_biglotto__anti_consensus_strategy__a454ddd26cef": Adapter(
            "b649.anti_consensus:BigLottoAntiConsensusStrategyAdapter"
        ),
        "legacy_biglotto__anti_consensus_strategy__a454ddd26cef__source_parity_v1": Adapter(
            "b649.spr3_source_parity:BigLottoAntiConsensusSourceParityAdapter"
        ),
        "legacy_biglotto__attention_replay_predictor__a811e2eb8215": Adapter(
            "b649.wave7:BigLottoAttentionReplayAdapter"
        ),
        "legacy_biglotto__auto_discovery_biglotto__06bcb164db84": Adapter(
            "b649.wave2:BigLottoAutoDiscoveryAdapter"
        ),
        "legacy_biglotto__auto_optimizer_alpha__7eaa9572e384": Adapter(
            "b649.wave6:BigLottoAutoOptimizerAlphaAdapter"
        ),
        "legacy_biglotto__backtest_10bet_biglotto__054e85b088be": Adapter(
            "b649.wave6:BigLottoTenBetBacktestAdapter"
        ),
        "legacy_biglotto__backtest_apriori__2abb53765703": Adapter(
            "b649.batch16:BigLottoBacktestAprioriAdapter"
        ),
        "legacy_biglotto__backtest_apriori__2abb53765703__source_parity_v1": Adapter(
            "b649.spr3_source_parity:BigLottoBacktestAprioriSourceParityAdapter"
        ),
        "legacy_biglotto__backtest_big_lotto_orthogonal_5bet__c4dff46c5a5e": Adapter(
            "b649.orthogonal_5bet:BigLottoOrthogonal5BetAdapter"
        ),
        "legacy_biglotto__backtest_biglotto_7bet_optimized__2881417de6f8": Source(
            "b649.source_wave29",
            "tools/backtest_biglotto_7bet_optimized.py",
            groups=7,
            min_history=1,
        ),
        "legacy_biglotto__backtest_biglotto_coldpool_15__2a80423e3cf5": Adapter(
            "b649.batch18:BigLottoColdPool15Adapter"
        ),
        "legacy_biglotto__backtest_biglotto_hot_stop_rebound__1794a8c507ae": Adapter(
            "b649.batch17:BigLottoBacktestBiglottoHotStopReboundAdapter"
        ),
        "legacy_biglotto__backtest_biglotto_markov_4bet__aefb54eb345b": Adapter(
            "b649.batch16:BigLottoTs3Markov4betAdapter"
        ),
        "legacy_biglotto__backtest_biglotto_portfolio__0b8100ce7ac8": Source(
            "b649.source_wave40", "tools/backtest_biglotto_portfolio.py", groups=4, min_history=100
        ),
        "legacy_biglotto__backtest_cluster_pivot_biglotto__b28957a6433e": Source(
            "b649.source_wave9",
            "tools/backtest_cluster_pivot_biglotto.py",
            groups=19,
            min_history=50,
        ),
        "legacy_biglotto__backtest_diversified_2bet__78b1d5f5121c": Source(
            "b649.source_history_wave5",
            "tools/backtest_diversified_2bet.py",
            groups=8,
            min_history=30,
        ),
        "legacy_biglotto__backtest_graph_method__dbc90b86f02a": Source(
            "b649.source_wave41", "tools/backtest_graph_method.py", groups=2, min_history=50
        ),
        "legacy_biglotto__backtest_moderate_selection__ab873585689f": Source(
            "b649.source_history_wave5",
            "tools/backtest_moderate_selection.py",
            groups=3,
            min_history=10,
        ),
        "legacy_biglotto__backtest_must_hit__909c91fd2fd0": Adapter(
            "b649.wave1:BigLottoMustHitTop6Adapter"
        ),
        "legacy_biglotto__backtest_p0p1_upgrade__15e895017d2f": Source(
            "b649.source_wave9", "tools/backtest_p0p1_upgrade.py", groups=10, min_history=1
        ),
        "legacy_biglotto__backtest_radical_strategy__e54cc0812bc6": Adapter(
            "b649.radical_gap:BigLottoRadicalGapBacktestAdapter"
        ),
        "legacy_biglotto__backtest_strategy_1__41ed79a6de62": Adapter(
            "b649.wave10:BigLottoBacktestStrategy1Adapter"
        ),
        "legacy_biglotto__backtest_sum_constraint__acb3b118300d": Adapter(
            "b649.batch17:BigLottoBacktestSumConstraintAdapter"
        ),
        "legacy_biglotto__backtest_sum_constraint__acb3b118300d__source_order_v1": Adapter(
            "b649.batch17:BigLottoBacktestSumConstraintSourceOrderV1Adapter"
        ),
        "legacy_biglotto__big_lotto_exhaustive_audit__694d353b7ca2": Adapter(
            "b649.wave11:BigLottoExhaustiveAuditAdapter"
        ),
        "legacy_biglotto__biglotto_2bet_final__7eaedb330a07": Adapter(
            "b649.wave3:BigLottoTwoBetFinalAdapter"
        ),
        "legacy_biglotto__biglotto_2bet_hedging__07a3aa455074": Adapter(
            "b649.2bet_hedging:BigLotto2BetHedgingAdapter"
        ),
        "legacy_biglotto__biglotto_2bet_optimizer__898ac9e38876": Adapter(
            "b649.wave3:BigLottoTwoBetOptimizerAdapter"
        ),
        "legacy_biglotto__biglotto_2bet_optimizer_v2__783226366ac3": Adapter(
            "b649.wave3:BigLottoTwoBetOptimizerV2Adapter"
        ),
        "legacy_biglotto__biglotto_3bet_optimizer__2835d6cb20c5": Adapter(
            "b649.wave4:BigLottoThreeBetOptimizerAdapter"
        ),
        "legacy_biglotto__biglotto_diversified_ensemble_v6__8caaac8fcb5d": Adapter(
            "b649.wave10:BigLottoDiversifiedEnsembleV6Adapter"
        ),
        "legacy_biglotto__biglotto_diversified_ensemble_v6__8caaac8fcb5d__source_parity_v1": Adapter(
            "b649.v6_source_parity:BigLottoDiversifiedEnsembleV6SourceParityAdapter"
        ),
        "legacy_biglotto__biglotto_tme_optimizer__62c6cb676bad": Adapter(
            "b649.wave4:BigLottoTMEOptimizerAdapter"
        ),
        "legacy_biglotto__cold_hunter_predict__9e89f2b41add": Adapter(
            "b649.batch15:BigLottoColdHunterPredictAdapter"
        ),
        "legacy_biglotto__concentrated_pool_predictor__a03b90705749": Adapter(
            "b649.concentrated_pool:BigLottoConcentratedPoolPredictorAdapter"
        ),
        "legacy_biglotto__constraint_filter_predictor__3a85b3995002": Adapter(
            "b649.constraint_filter:BigLottoConstraintFilterPredictorAdapter"
        ),
        "legacy_biglotto__cooccurrence_graph__25fa2e473092": Adapter(
            "b649.cooccurrence_graph:BigLottoCooccurrenceGraphAdapter"
        ),
        "legacy_biglotto__core_satellite__2e82891003b3": Adapter(
            "b649.wave2:BigLottoCoreSatelliteAdapter"
        ),
        "legacy_biglotto__core_satellite__611284461323": Adapter(
            "b649.wave11:BigLottoCoreSatelliteRandomNativeAdapter"
        ),
        "legacy_biglotto__covering_strategy_research__214ecc206fc9": Adapter(
            "b649.batch16:BigLottoCoveringStrategyResearchAdapter"
        ),
        "legacy_biglotto__covering_strategy_research__214ecc206fc9__source_order_v1": Adapter(
            "b649.batch16:BigLottoCoveringStrategyResearchSourceOrderV1Adapter"
        ),
        "legacy_biglotto__dynamic_frequency_predictor__36e5bf9998ac": Adapter(
            "b649.wave1:BigLottoDynamicFrequencyAdapter"
        ),
        "legacy_biglotto__enhanced_dual_bet_predictor__d5b3de348d01": Adapter(
            "b649.wave10:BigLottoEnhancedDualBetAdapter"
        ),
        "legacy_biglotto__exhaustive_nbet_benchmark__7e19a8676bfd": Source(
            "b649.source_wave11", "tools/exhaustive_nbet_benchmark.py", groups=65, min_history=500
        ),
        "legacy_biglotto__feasibility_benchmark_biglotto__793823a0c3f8": Source(
            "b649.source_wave33", "tools/feasibility_benchmark_biglotto.py", groups=8, min_history=1
        ),
        "legacy_biglotto__frontend_auto_optimize_strategy__a121d28125c6": Adapter(
            "b649.frontend_auto_optimize_causal:BigLottoFrontendAutoOptimizeCausalAdapter"
        ),
        "legacy_biglotto__frontend_auto_optimize_strategy__a121d28125c6__source_parity_v1": Adapter(
            "b649.spr3_source_parity:BigLottoFrontendAutoOptimizeSourceParityAdapter"
        ),
        "legacy_biglotto__frontend_bayesian_strategy__baa3045817fb": Adapter(
            "b649.frontend_bayesian:BigLottoFrontendBayesianAdapter"
        ),
        "legacy_biglotto__frontend_collaborative_hybrid__97d79db161ba": Seeded(
            "b649.frontend_collaborative:BigLottoFrontendCollaborativeHybridAdapter"
        ),
        "legacy_biglotto__frontend_deviation_strategy__3c895052122e": Adapter(
            "b649.frontend_deviation:BigLottoFrontendDeviationAdapter"
        ),
        "legacy_biglotto__frontend_frequency_strategy__2e3e8febb5f1": Adapter(
            "b649.frontend_frequency:BigLottoFrontendFrequencyAdapter"
        ),
        "legacy_biglotto__frontend_hot_cold_mix_strategy__92e0540fac02": Adapter(
            "b649.frontend_hot_cold:BigLottoFrontendHotColdAdapter"
        ),
        "legacy_biglotto__frontend_markov_strategy__2fc1cafea55c": Adapter(
            "b649.frontend_markov:BigLottoFrontendMarkovAdapter"
        ),
        "legacy_biglotto__frontend_ml_features__3a4324bc2aa9": Seeded(
            "b649.frontend_ml:BigLottoFrontendMLFeatureWeightedAdapter"
        ),
        "legacy_biglotto__frontend_ml_forest__3a4324bc2aa9": Seeded(
            "b649.frontend_ml:BigLottoFrontendMLRandomForestAdapter"
        ),
        "legacy_biglotto__frontend_ml_genetic__3a4324bc2aa9": Seeded(
            "b649.frontend_ml:BigLottoFrontendMLGeneticAdapter"
        ),
        "legacy_biglotto__frontend_monte_carlo_strategy__9d8fe030546e": Seeded(
            "b649.frontend_monte_carlo:BigLottoFrontendMonteCarloAdapter"
        ),
        "legacy_biglotto__frontend_number_pairs_strategy__72ebb17b5a96": Seeded(
            "b649.frontend_number_pairs:BigLottoFrontendNumberPairsAdapter"
        ),
        "legacy_biglotto__frontend_odd_even_balance_strategy__5b7f125437d0": Adapter(
            "b649.frontend_odd_even:BigLottoFrontendOddEvenBalanceAdapter"
        ),
        "legacy_biglotto__frontend_statistical_analysis_strategy__a9364825de2a": Seeded(
            "b649.frontend_statistical_analysis:BigLottoFrontendStatisticalAnalysisAdapter"
        ),
        "legacy_biglotto__frontend_sum_range_strategy__4941213e6c46": Adapter(
            "b649.frontend_sum_range:BigLottoFrontendSumRangeAdapter"
        ),
        "legacy_biglotto__frontend_trend_strategy__a5f4554c80ef": Adapter(
            "b649.frontend_trend:BigLottoFrontendTrendAdapter"
        ),
        "legacy_biglotto__frontend_unified_ensemble_advanced__8f1183a9d8a7": Seeded(
            "b649.frontend_unified_ensemble:BigLottoFrontendUnifiedEnsembleAdvancedAdapter"
        ),
        "legacy_biglotto__frontend_unified_ensemble_combined__8f1183a9d8a7": Adapter(
            "b649.frontend_unified_ensemble:BigLottoFrontendUnifiedEnsembleCombinedAdapter"
        ),
        "legacy_biglotto__frontend_unified_ensemble_combined__8f1183a9d8a7__source_parity_v1": Adapter(
            "b649.spr3_source_parity:BigLottoFrontendUnifiedEnsembleCombinedSourceParityAdapter"
        ),
        "legacy_biglotto__frontend_unified_ensemble_weighted__8f1183a9d8a7": Seeded(
            "b649.frontend_unified_ensemble:BigLottoFrontendUnifiedEnsembleWeightedAdapter"
        ),
        "legacy_biglotto__frontend_wheeling_strategy__ce978baff05b": Seeded(
            "b649.frontend_wheeling:BigLottoFrontendWheelingAdapter"
        ),
        "legacy_biglotto__frontend_zone_balance_strategy__6a016aa83b3e": Adapter(
            "b649.frontend_zone_balance:BigLottoFrontendZoneBalanceAdapter"
        ),
        "legacy_biglotto__gap_pressure_scorer__5e862ef27ee6": Adapter(
            "b649.batch15:BigLottoGapPressureScorerAdapter"
        ),
        "legacy_biglotto__graph_predictor__cd70713a5709": Adapter(
            "b649.wave1:BigLottoGraphPredictorAdapter"
        ),
        "legacy_biglotto__high_prize_trend_optimizer__0fc72409150e": Adapter(
            "b649.wave2:BigLottoHighPrizeTrendAdapter"
        ),
        "legacy_biglotto__high_prize_trend_optimizer__0fc72409150e__disjoint_repair_v1": Adapter(
            "b649.disjoint_repair:BigLottoHighPrizeTrendDisjointRepairAdapter"
        ),
        "legacy_biglotto__hot_cooccurrence_analyzer__48121f27d7ee": Adapter(
            "b649.wave1:BigLottoHotCooccurrenceAdapter"
        ),
        "legacy_biglotto__hpsb_optimizer__cf5cd7d971e8": Adapter(
            "b649.wave14:BigLottoHpsbOptimizerAdapter"
        ),
        "legacy_biglotto__minimal_dual_bet_strategy__3c9657df7ff4": Adapter(
            "b649.minimal_dual_bet:BigLottoMinimalDualBetStrategyAdapter"
        ),
        "legacy_biglotto__moderate_rank_predict__9e89f2b41add": Adapter(
            "b649.batch15:BigLottoModerateRankPredictAdapter"
        ),
        "legacy_biglotto__negative_selection_biglotto__98f860c52cc2": Adapter(
            "b649.wave12:BigLottoNegativeSelectionBiglottoAdapter"
        ),
        "legacy_biglotto__negative_selection_biglotto__98f860c52cc2__warmup_successor_v1": Adapter(
            "b649.warmup_successors:BigLottoNegativeSelectionWarmupSuccessorAdapter"
        ),
        "legacy_biglotto__optimize_moderate_selection__7e2c3a0ab92f": Source(
            "b649.source_wave12", "tools/optimize_moderate_selection.py", groups=360, min_history=50
        ),
        "legacy_biglotto__optimized_ensemble__e05e0fde22d7": Adapter(
            "b649.wave4:BigLottoOptimizedEnsembleAdapter"
        ),
        "legacy_biglotto__optimized_ensemble__e05e0fde22d7__source_parity_v1": Adapter(
            "b649.spr4_source_parity:BigLottoOptimizedEnsembleSourceParityAdapter"
        ),
        "legacy_biglotto__orthogonal_2bet_optimizer__aa51b0e5e4a4": Adapter(
            "b649.orthogonal_2bet:BigLottoOrthogonal2BetAdapter"
        ),
        "legacy_biglotto__power_fourier_rhythm__cb75e72e4c94": Adapter(
            "b649.power_fourier_rhythm:BigLottoPowerFourierRhythmAdapter"
        ),
        "legacy_biglotto__predict_5me_115000004__8a1c06ce1bdd": Adapter(
            "b649.wave7:BigLottoFiveMeAdapter"
        ),
        "legacy_biglotto__predict_big_lotto_smart_2bet__7acdaab1bd0a": Adapter(
            "b649.wave7:BigLottoSmartTwoBetAdapter"
        ),
        "legacy_biglotto__predict_biglotto_115000002_zone_balance__8febca575f5d": Adapter(
            "b649.wave7:BigLottoZoneBalanceFiveAdapter"
        ),
        "legacy_biglotto__predict_biglotto_115000002_zone_balance__8febca575f5d__disjoint_repair_v1": Adapter(
            "b649.disjoint_repair:BigLottoZoneBalanceFiveDisjointRepairAdapter"
        ),
        "legacy_biglotto__predict_biglotto_115000007_2bets__3dc7842c0511": Adapter(
            "b649.wave4:BigLottoTwoBetElitePredictorAdapter"
        ),
        "legacy_biglotto__predict_biglotto_6bets_cluster__1fd9e8a7ae2a": Adapter(
            "b649.wave5:BigLottoSixBetClusterAdapter", warmup=3
        ),
        "legacy_biglotto__predict_biglotto_7bets__778d3a46678e": Source(
            "b649.source_wave28", "tools/predict_biglotto_7bets.py", groups=7, min_history=1
        ),
        "legacy_biglotto__predict_biglotto_7bets_cluster__8f55b5d94669": Adapter(
            "b649.wave5:BigLottoSevenBetClusterAdapter", warmup=3
        ),
        "legacy_biglotto__predict_biglotto_7bets_cluster__8f55b5d94669__disjoint_repair_v1": Adapter(
            "b649.disjoint_repair:BigLottoSevenBetClusterDisjointRepairAdapter", warmup=3
        ),
        "legacy_biglotto__predict_biglotto_apriori__cda690ae84c2": Adapter(
            "b649.apriori:BigLottoAprioriPredictorAdapter", warmup=9
        ),
        "legacy_biglotto__predict_biglotto_apriori__cda690ae84c2__disjoint_repair_v1": Adapter(
            "b649.disjoint_repair:BigLottoAprioriDisjointRepairAdapter", warmup=9
        ),
        "legacy_biglotto__predict_biglotto_apriori__cda690ae84c2__disjoint_repair_v1__warmup_successor_v1": Adapter(
            "b649.warmup_successors:BigLottoAprioriDisjointRepairWarmupSuccessorAdapter"
        ),
        "legacy_biglotto__predict_biglotto_apriori__cda690ae84c2__warmup_successor_v1": Adapter(
            "b649.warmup_successors:BigLottoAprioriWarmupSuccessorAdapter"
        ),
        "legacy_biglotto__predict_biglotto_echo_2bet__59c20b25b1fa": Adapter(
            "b649.wave5:BigLottoEchoTwoBetAdapter"
        ),
        "legacy_biglotto__predict_biglotto_echo_phase2__51c44b5c13d4": Adapter(
            "b649.wave1:BigLottoEchoPhase2Adapter"
        ),
        "legacy_biglotto__predict_biglotto_echo_phase2__51c44b5c13d4__disjoint_repair_v1": Adapter(
            "b649.disjoint_repair:BigLottoEchoPhase2DisjointRepairAdapter"
        ),
        "legacy_biglotto__predict_biglotto_elite7__eb46a9856446": Adapter(
            "b649.wave5:BigLottoEliteSevenAdapter"
        ),
        "legacy_biglotto__predict_biglotto_elite7__eb46a9856446__disjoint_repair_v1": Adapter(
            "b649.disjoint_repair:BigLottoEliteSevenDisjointRepairAdapter"
        ),
        "legacy_biglotto__predict_biglotto_quad_strike__e202e664208f": Adapter(
            "b649.quad_strike:BigLottoQuadStrikeAdapter"
        ),
        "legacy_biglotto__predict_biglotto_radical__1f1c6e060b19": Source(
            "b649.source_wave31", "tools/predict_biglotto_radical.py", groups=1, min_history=1
        ),
        "legacy_biglotto__predict_biglotto_triple_strike__dad1c50d1504": Adapter(
            "b649.batch17:BigLottoPredictBiglottoTripleStrikeAdapter"
        ),
        "legacy_biglotto__predict_evolutionary_gum__b3e96cf483b0": Adapter(
            "b649.batch16:BigLottoPredictEvolutionaryGumAdapter"
        ),
        "legacy_biglotto__pure_cold_predict__9e89f2b41add": Adapter(
            "b649.batch15:BigLottoPureColdPredictAdapter"
        ),
        "legacy_biglotto__quick_ml_predict__8b7ba0b52e2d": Adapter(
            "b649.wave12:BigLottoQuickMlPredictAdapter"
        ),
        "legacy_biglotto__rebound_aware_predict__9e89f2b41add": Adapter(
            "b649.batch15:BigLottoReboundAwarePredictAdapter"
        ),
        "legacy_biglotto__research_true_orthogonal__d8652a872a49": Source(
            "b649.source_wave9", "tools/research_true_orthogonal.py", groups=21, min_history=100
        ),
        "legacy_biglotto__research_variant_history__149648f9fffc": Adapter(
            "b649.wave5:BigLottoVariantHistoryAdapter"
        ),
        "legacy_biglotto__short_window_deviation_predict__9e89f2b41add": Adapter(
            "b649.batch15:BigLottoShortWindowDeviationPredictAdapter"
        ),
        "legacy_biglotto__smart_multi_bet__613c62c1f192": Adapter(
            "b649.smart_multi_bet:BigLottoSmartMultiBetAdapter"
        ),
        "legacy_biglotto__social_wisdom_predictor__a00829b5d875": Adapter(
            "b649.wave12:BigLottoSocialWisdomPredictorAdapter"
        ),
        "legacy_biglotto__social_wisdom_predictor__a00829b5d875__disjoint_repair_v1": Adapter(
            "b649.disjoint_repair:BigLottoSocialWisdomDisjointRepairAdapter"
        ),
        "legacy_biglotto__test_4bet_dcb__3c7e3e661ad8": Adapter(
            "b649.wave13:BigLottoTestFourBetDcbAdapter"
        ),
        "legacy_biglotto__test_asm__d39a233a4c75": Adapter("b649.wave13:BigLottoTestAsmAdapter"),
        "legacy_biglotto__test_cag__7ca5343dfedd": Adapter("b649.wave9:BigLottoCagAdapter"),
        "legacy_biglotto__test_ces__78d17c530ab8": Adapter("b649.wave8:BigLottoCesThreeAdapter"),
        "legacy_biglotto__test_cluster_cover__5b43959e7c55": Adapter(
            "b649.wave9:BigLottoClusterCoverAdapter"
        ),
        "legacy_biglotto__test_dcb__c3299c25ca59": Adapter("b649.wave13:BigLottoTestDcbAdapter"),
        "legacy_biglotto__test_dm_dms_biglotto__bad71858012d": Adapter(
            "b649.batch15:BigLottoTestDmDmsBiglottoAdapter"
        ),
        "legacy_biglotto__test_dms__b63442289bd5": Adapter("b649.wave8:BigLottoDmsThreeAdapter"),
        "legacy_biglotto__test_dms_biglotto__10e39919c3a1": Adapter(
            "b649.batch15:BigLottoTestDmsBiglottoAdapter"
        ),
        "legacy_biglotto__test_ecp__c9d5ac6decdd": Adapter("b649.wave14:BigLottoTestEcpAdapter"),
        "legacy_biglotto__test_greedy_optimizer__82df7f878ece": Adapter(
            "b649.wave8:BigLottoGreedyThreeAdapter"
        ),
        "legacy_biglotto__test_mwsc__ba37643d6a3b": Adapter("b649.wave8:BigLottoMwscThreeAdapter"),
        "legacy_biglotto__test_pce__9c0cf22b4217": Adapter("b649.wave14:BigLottoTestPceAdapter"),
        "legacy_biglotto__test_pce__9c0cf22b4217__disjoint_repair_v1": Adapter(
            "b649.disjoint_repair:BigLottoTestPceDisjointRepairAdapter"
        ),
        "legacy_biglotto__test_tme__f3bb5106dfe3": Adapter("b649.wave6:BigLottoTmeThreeAdapter"),
        "legacy_biglotto__test_zdp__e80cc7e95453": Adapter("b649.wave9:BigLottoZdpAdapter"),
        "legacy_biglotto__verify_elite7_claim__937afa8d6133": Source(
            "b649.source_wave29", "tools/verify_elite7_claim.py", groups=7, min_history=1
        ),
        "legacy_biglotto__verify_gemini_2bet_claim__d5ca233aa776": Adapter(
            "b649.wave6:BigLottoGeminiTwoBetVerifierAdapter"
        ),
        "legacy_biglotto__verify_gemini_3bet_claim__05734b9e2afe": Source(
            "b649.source_wave27", "tools/verify_gemini_3bet_claim.py", groups=3, min_history=50
        ),
        "legacy_biglotto__verify_gemini_phase2_claim__6407a8f39519": Adapter(
            "b649.wave7:BigLottoGeminiPhaseTwoVerifierAdapter"
        ),
        "legacy_biglotto__verify_markov_vs_triple_2bet__2094ee4bc361": Adapter(
            "b649.batch18:BigLottoMarkovTriple4BetAdapter"
        ),
        "legacy_biglotto__zone_momentum_predict__9e89f2b41add": Adapter(
            "b649.batch15:BigLottoZoneMomentumPredictAdapter"
        ),
        "legacy_biglotto__zone_split__b6144f9d479f": Adapter(
            "b649.wave11:BigLottoZoneSplitRandomNativeAdapter"
        ),
        "legacy_composite__quick_predict_5bet_ts3_markov_freqort": Adapter(
            "b649.composite_quick_predict_5bet:BigLottoCompositeQuickPredict5BetAdapter"
        ),
        "research_biglotto__quick_ml_corrected_successor_v2": Adapter(
            "b649.quickml_corrected_successor_v2:BigLottoQuickMlCorrectedSuccessorV2Adapter"
        ),
        "research_biglotto__quick_ml_pattern_bounds_v1": Adapter(
            "b649.quick_ml_pattern_bounds:BigLottoQuickMlPatternBoundsAdapter"
        ),
        "research_biglotto__radical_recorded_causal_successor_v1": Adapter(
            "b649.radical_recorded_successor:BigLottoRecordedRadicalSuccessor"
        ),
        "research_biglotto__zone_momentum_complete_v1": Adapter(
            "b649.batch15:BigLottoZoneMomentumCompleteAdapter"
        ),
        "research_biglotto_eh03_k5_saved_portfolio_gate_v1": Adapter(
            "b649.eh_k5_gates:BigLottoEH03RecurrenceGateAdapter"
        ),
        "research_biglotto_eh06_k5_event_kernel_gate_v1": Adapter(
            "b649.eh_k5_gates:BigLottoEH06EventKernelGateAdapter"
        ),
        "research_biglotto_eh07_k5_nvar_gate_v1": Adapter(
            "b649.eh_k5_gates:BigLottoEH07NvarGateAdapter"
        ),
        "research_biglotto_eh08_k5_h0_persistence_gate_v1": Adapter(
            "b649.eh_k5_gates:BigLottoEH08H0PersistenceGateAdapter"
        ),
        "research_biglotto_eh11_k5_saved_portfolio_gate_v1": Adapter(
            "b649.eh_k5_gates:BigLottoEH11MmdGateAdapter"
        ),
        "research_biglotto_eh12_k5_saved_portfolio_gate_v1": Adapter(
            "b649.eh_k5_gates:BigLottoEH12WassersteinGateAdapter"
        ),
        "research_biglotto_eh15_k5_changepoint_gate_v1": Adapter(
            "b649.eh_k5_gates:BigLottoEH15ChangePointGateAdapter"
        ),
        "research_biglotto_fixed_best_known_layout_k41_r5": Fixed(41, "41-r5"),
        "research_biglotto_fixed_best_known_layout_k42_r5": Fixed(42, "42-r5"),
        "research_biglotto_fixed_best_known_layout_k44_r5": Fixed(44, "44-r5"),
        "research_biglotto_fixed_best_known_layout_k55_r5": Fixed(55, "55-r5"),
        "research_biglotto_fixed_best_known_layout_k56_r5": Fixed(56, "56-r5"),
        "research_biglotto_fixed_best_known_layout_k57_r5": Fixed(57, "57-r5"),
        "research_biglotto_fixed_best_known_layout_k58_r5": Fixed(58, "58-r5"),
        "research_biglotto_fixed_best_known_layout_k59_r5": Fixed(59, "59-r5"),
        "research_biglotto_fixed_best_known_layout_k60_r5": Fixed(60, "60-r5"),
        "research_biglotto_fixed_best_known_layout_k61_r5": Fixed(61, "61-r5"),
        "research_biglotto_fixed_best_known_layout_k62_r5": Fixed(62, "62-r5"),
        "research_biglotto_fixed_best_known_layout_k63_r5": Fixed(63, "63-r5"),
        "research_biglotto_fixed_best_known_layout_k64_r5": Fixed(64, "64-r5"),
        "research_biglotto_fixed_best_known_layout_k65_r5": Fixed(65, "65-r5"),
        "research_biglotto_fixed_best_known_layout_k66_r5": Fixed(66, "66-r5"),
        "research_biglotto_fixed_best_known_layout_k67_r5": Fixed(67, "67-r5"),
        "research_biglotto_fixed_best_known_layout_k68_r5": Fixed(68, "68-r5"),
        "research_biglotto_fixed_best_known_layout_k69_r5": Fixed(69, "69-r5"),
        "research_biglotto_fixed_best_known_layout_k70_r5": Fixed(70, "70-r5"),
        "research_biglotto_fixed_best_known_layout_k11_r1": Fixed(11),
        "research_biglotto_fixed_best_known_layout_k12_r1": Fixed(12),
        "research_biglotto_fixed_best_known_layout_k13_r1": Fixed(13),
        "research_biglotto_fixed_best_known_layout_k14_r1": Fixed(14),
        "research_biglotto_fixed_best_known_layout_k15_r1": Fixed(15),
        "research_biglotto_fixed_best_known_layout_k16_r1": Fixed(16),
        "research_biglotto_fixed_best_known_layout_k17_r1": Fixed(17),
        "research_biglotto_fixed_best_known_layout_k18_r1": Fixed(18),
        "research_biglotto_fixed_best_known_layout_k19_r1": Fixed(19),
        "research_biglotto_fixed_best_known_layout_k20_r1": Fixed(20),
        "research_biglotto_fixed_best_known_layout_k21_flr5": Fixed(21),
        "research_biglotto_fixed_best_known_layout_k22_flr5": Fixed(22, "22-flr5"),
        "research_biglotto_fixed_best_known_layout_k22_r4": Fixed(22, "22-r4"),
        "research_biglotto_fixed_best_known_layout_k23_flr5": Fixed(23),
        "research_biglotto_fixed_best_known_layout_k23_r4": Fixed(23, "23-r4"),
        "research_biglotto_fixed_best_known_layout_k24_r4": Fixed(24, "24-r4"),
        "research_biglotto_fixed_best_known_layout_k25_flr6": Fixed(25, "25-flr6"),
        "research_biglotto_fixed_best_known_layout_k26_flr5": Fixed(26),
        "research_biglotto_fixed_best_known_layout_k26_r4": Fixed(26, "26-r4"),
        "research_biglotto_fixed_best_known_layout_k27_flr5": Fixed(27, "27-flr5"),
        "research_biglotto_fixed_best_known_layout_k27_r4": Fixed(27, "27-r4"),
        "research_biglotto_fixed_best_known_layout_k28_flr5": Fixed(28),
        "research_biglotto_fixed_best_known_layout_k28_r4": Fixed(28, "28-r4"),
        "research_biglotto_fixed_best_known_layout_k29_flr5": Fixed(29),
        "research_biglotto_fixed_best_known_layout_k29_r4": Fixed(29, "29-r4"),
        "research_biglotto_fixed_best_known_layout_k30_flr5": Fixed(30),
        "research_biglotto_fixed_best_known_layout_k30_r4": Fixed(30, "30-r4"),
        "research_biglotto_fixed_best_known_layout_k31_r4": Fixed(31, "31-r4"),
        "research_biglotto_fixed_best_known_layout_k32_r4": Fixed(32, "32-r4"),
        "research_biglotto_fixed_best_known_layout_k33_r4": Fixed(33, "33-r4"),
        "research_biglotto_fixed_best_known_layout_k34_r4": Fixed(34, "34-r4"),
        "research_biglotto_fixed_best_known_layout_k35_flr6": Fixed(35, "35-flr6"),
        "research_biglotto_fixed_best_known_layout_k36_r4": Fixed(36, "36-r4"),
        "research_biglotto_fixed_best_known_layout_k37_r4": Fixed(37, "37-r4"),
        "research_biglotto_fixed_best_known_layout_k38_r4": Fixed(38, "38-r4"),
        "research_biglotto_fixed_best_known_layout_k39_r4": Fixed(39, "39-r4"),
        "research_biglotto_fixed_best_known_layout_k40_flr6": Fixed(40, "40-flr6"),
        "research_biglotto_fixed_best_known_layout_k40_r4": Fixed(40, "40-r4"),
        "research_biglotto_fixed_best_known_layout_k41_r3": Fixed(41, "41-r3"),
        "research_biglotto_fixed_best_known_layout_k42_r4": Fixed(42, "42-r4"),
        "research_biglotto_fixed_best_known_layout_k43_r4": Fixed(43, "43-r4"),
        "research_biglotto_fixed_best_known_layout_k44_r4": Fixed(44, "44-r4"),
        "research_biglotto_fixed_best_known_layout_k45_flr5": Fixed(45, "45-flr5"),
        "research_biglotto_fixed_best_known_layout_k45_r4": Fixed(45, "45-r4"),
        "research_biglotto_fixed_best_known_layout_k46_r4": Fixed(46, "46-r4"),
        "research_biglotto_fixed_best_known_layout_k47_r4": Fixed(47, "47-r4"),
        "research_biglotto_fixed_best_known_layout_k48_r4": Fixed(48, "48-r4"),
        "research_biglotto_fixed_best_known_layout_k49_r3": Fixed(49, "49-r3"),
        "research_biglotto_fixed_best_known_layout_k50_flr5": Fixed(50, "50-flr5"),
        "research_biglotto_fixed_best_known_layout_k50_r4": Fixed(50, "50-r4"),
        "research_biglotto_fixed_best_known_layout_k51_r4": Fixed(51, "51-r4"),
        "research_biglotto_fixed_best_known_layout_k52_r4": Fixed(52, "52-r4"),
        "research_biglotto_fixed_best_known_layout_k53_r4": Fixed(53, "53-r4"),
        "research_biglotto_fixed_best_known_layout_k54_flr6": Fixed(54, "54-flr6"),
        "research_biglotto_fixed_best_known_layout_k54_r4": Fixed(54, "54-r4"),
        "research_biglotto_fixed_best_known_layout_k9_r1": Fixed(9),
        "research_biglotto_fixed_r3_control_k25_flr6": Fixed(25),
        "research_biglotto_fixed_r3_control_k35_flr6": Fixed(35, "35-r3"),
        "research_biglotto_fixed_r3_control_k40_flr6": Fixed(40, "40-r3"),
        "research_biglotto_fixed_r3_control_k54_flr6": Fixed(54, "54-r3"),
        "research_bocpd_conditional_portfolio_k2": Adapter(
            "b649.bocpd_conditional_portfolio:BigLottoBocpdConditionalPortfolioK2Adapter"
        ),
        "research_bocpd_conditional_portfolio_k3": Adapter(
            "b649.bocpd_conditional_portfolio:BigLottoBocpdConditionalPortfolioK3Adapter"
        ),
        "research_causal_hypergeometric_transition_k2": Adapter(
            "b649.causal_hypergeometric_transition:BigLottoHypergeometricTransitionK2Adapter"
        ),
        "research_causal_hypergeometric_transition_k3": Adapter(
            "b649.causal_hypergeometric_transition:BigLottoHypergeometricTransitionK3Adapter"
        ),
        "research_causal_renewal_hazard_k2": Adapter(
            "b649.causal_renewal_hazard:BigLottoCausalRenewalHazardK2Adapter"
        ),
        "research_causal_renewal_hazard_k3": Adapter(
            "b649.causal_renewal_hazard:BigLottoCausalRenewalHazardK3Adapter"
        ),
        "research_causal_renewal_hazard_k5": Adapter(
            "b649.causal_renewal_hazard:BigLottoCausalRenewalHazardK5Adapter"
        ),
        "research_conditional_transfer_entropy_k2": Adapter(
            "b649.conditional_te:BigLottoConditionalTEK2Adapter"
        ),
        "research_conditional_transfer_entropy_k3": Adapter(
            "b649.conditional_te:BigLottoConditionalTEK3Adapter"
        ),
        "research_conditional_transfer_entropy_k5": Adapter(
            "b649.conditional_te:BigLottoConditionalTEK5Adapter"
        ),
        "research_cwmc_borda10_interleaved_tail_k5_r8": Adapter(
            "b649.borda_interleaved_k5:BordaInterleavedTailK5"
        ),
        "research_cwmc_consensus_borda10_ascending_k5_r6": Adapter(
            "b649.consensus_k5:ConsensusAscendingSupplementK5"
        ),
        "research_cwmc_consensus_borda10_ranked_k5_r6": Adapter(
            "b649.consensus_k5:ConsensusRankedSupplementK5"
        ),
        "research_cwmc_fixed_disjoint_k5_r2": Adapter(
            "b649.wide_marginal_coverage:FixedDisjointK5"
        ),
        "research_cwmc_fixed_k5": Adapter("b649.marginal_coverage:FixedLayoutK5"),
        "research_cwmc_low_overlap_k5": Adapter("b649.marginal_coverage:LowOverlapK5"),
        "research_cwmc_rank30_consecutive_k5_r3": Adapter("b649.rank30_k5:Rank30K5"),
        "research_cwmc_rank30_interleaved_tail_k5_r6": Adapter(
            "b649.tail_blocks_k5:InterleavedRank30TailK5"
        ),
        "research_cwmc_rank30_serpentine_k5_r3": Adapter("b649.rank30_k5:Rank30SerpentineK5"),
        "research_cwmc_uniform_k5": Adapter("b649.marginal_coverage:UniformCoverageK5"),
        "research_cwmc_uniform_pool10_k5_r2": Adapter(
            "b649.wide_marginal_coverage:UniformPool10K5"
        ),
        "research_cwmc_uniform_pool12_k5_r2": Adapter(
            "b649.wide_marginal_coverage:UniformPool12K5"
        ),
        "research_cwmc_uniform_pool14_exchange_k5_r3": Adapter(
            "b649.swap_k5:ExchangeUniformPool14K5"
        ),
        "research_cwmc_uniform_pool14_k5_r2": Adapter(
            "b649.wide_marginal_coverage:UniformPool14K5"
        ),
        "research_cwmc_uniform_pool15_exchange_k5_r3": Adapter(
            "b649.swap_k5:ExchangeUniformPool15K5"
        ),
        "research_cwmc_uniform_pool15_k5_r2": Adapter(
            "b649.wide_marginal_coverage:UniformPool15K5"
        ),
        "research_cwmc_weighted10_ranked_supplement_k5_r4": Adapter(
            "b649.cross_k5:WeightedRankedSupplementK5"
        ),
        "research_cwmc_weighted_k5": Adapter("b649.marginal_coverage:MarginalCoverageK5"),
        "research_cwmc_weighted_pool10_front12_partition_k5_r4": Adapter(
            "b649.front12_k5:FrontTwoPartitionK5"
        ),
        "research_cwmc_weighted_pool10_k5_r2": Adapter(
            "b649.wide_marginal_coverage:WeightedPool10K5"
        ),
        "research_cwmc_weighted_pool12_k5_r2": Adapter(
            "b649.wide_marginal_coverage:WeightedPool12K5"
        ),
        "research_cwmc_weighted_pool14_exchange_k5_r3": Adapter(
            "b649.swap_k5:ExchangeWeightedPool14K5"
        ),
        "research_cwmc_weighted_pool14_k5_r2": Adapter(
            "b649.wide_marginal_coverage:WeightedPool14K5"
        ),
        "research_cwmc_weighted_pool15_exchange_k5_r3": Adapter(
            "b649.swap_k5:ExchangeWeightedPool15K5"
        ),
        "research_cwmc_weighted_pool15_k5_r2": Adapter(
            "b649.wide_marginal_coverage:WeightedPool15K5"
        ),
        "research_k5_switch_r9_orthogonal_quick_251": Adapter(
            "b649.switch_r9:BigLottoSwitchR9Adapter"
        ),
    },
    "P638": {
        "cold_complement_2bet": Formula(
            "shared.p638_wave1:_cold_complement_tickets", groups=2, min_history=30
        ),
        "fourier30_markov30_2bet": Formula(
            "shared.p638_wave1:_fourier30_markov30_tickets", groups=2, min_history=30
        ),
        "fourier_rhythm_3bet": Formula(
            "shared.p638_wave1:_fourier_rhythm_tickets", groups=3, min_history=30
        ),
        "fourier_rhythm_3bet__source_fft_v1": Formula(
            "p638.source_fft:_fourier_rhythm_source_fft_tickets", groups=3, min_history=30
        ),
        "lag_reversion_2bet": Formula(
            "p638.wave2:_lag_reversion_tickets", groups=2, min_history=30
        ),
        "lag_reversion_2bet__source_parity_v1": Formula(
            "p638.spr4_source_parity:_lag", groups=2, min_history=30
        ),
        "midfreq_fourier_2bet": Formula(
            "shared.p638_wave1:_midfreq_fourier_tickets", groups=2, min_history=30
        ),
        "midfreq_fourier_2bet__source_fft_v1": Formula(
            "p638.source_fft:_midfreq_fourier_source_fft_tickets", groups=2, min_history=30
        ),
        "midfreq_fourier_mk_3bet": Formula(
            "shared.p638_wave1:_midfreq_fourier_mk_tickets", groups=3, min_history=30
        ),
        "midfreq_fourier_mk_3bet__source_fft_v1": Formula(
            "p638.source_fft:_midfreq_fourier_mk_source_fft_tickets", groups=3, min_history=30
        ),
        "power_apriori_2bet": Formula("p638.wave2:_apriori_tickets", groups=2, min_history=30),
        "power_apriori_2bet__source_parity_v1": Formula(
            "p638.spr4_source_parity:_apriori", groups=2, min_history=30
        ),
        "power_apriori_ext_4bet": Formula(
            "p638.wave2:_apriori_ext_4bet_tickets", groups=4, min_history=50
        ),
        "power_apriori_ext_4bet__warmup_successor_v1": Formula(
            "p638.wave2:_apriori_ext_4bet_tickets", groups=4, min_history=100
        ),
        "power_biglotto_asm_3bet__source_v1": Formula(
            "p638.source_v1:_asm_source_v1", groups=3, min_history=30
        ),
        "power_biglotto_auto_optimizer_alpha_25bet__source_v1": Formula(
            "p638.source_v1:_auto_optimizer_source_v1", groups=25, min_history=30
        ),
        "power_biglotto_backtest_10bet": Formula(
            "shared.portable_wave4:_backtest_10bet", groups=10, min_history=30
        ),
        "power_biglotto_cag_3bet__source_v1": Formula(
            "p638.source_v1:_cag_source_v1", groups=3, min_history=30
        ),
        "power_biglotto_cold_hunter_1bet": Formula(
            "p638.wave6:cold_hunter", groups=1, min_history=30
        ),
        "power_biglotto_core_satellite_12bet": Formula(
            "shared.portable_wave4:_core_satellite_12bet", groups=12, min_history=30
        ),
        "power_biglotto_deviation_2bet": Formula(
            "shared.portable_wave3:_deviation_tickets", groups=2, min_history=100
        ),
        "power_biglotto_diversified_ensemble_v6_3bet": Formula(
            "shared.portable_wave5:_diversified_ensemble_v6", groups=3, min_history=30
        ),
        "power_biglotto_dm_dms_2bet__source_v1": Formula(
            "p638.source_v1:_dm_dms_source_v1", groups=2, min_history=30
        ),
        "power_biglotto_dms_1bet__source_v1": Formula(
            "p638.source_v1:_dms_solo_source_v1", groups=1, min_history=30
        ),
        "power_biglotto_dms_3bet__source_v1": Formula(
            "p638.source_v1:_dms_source_v1", groups=3, min_history=30
        ),
        "power_biglotto_dynamic_frequency_1bet": Formula(
            "shared.portable_wave3:_dynamic_frequency_tickets", groups=1, min_history=200
        ),
        "power_biglotto_echo_2bet": Formula(
            "shared.portable_wave4:_echo_2bet", groups=2, min_history=30
        ),
        "power_biglotto_elite_7bet": Formula(
            "shared.portable_wave4:_elite_7bet", groups=7, min_history=30
        ),
        "power_biglotto_enhanced_dual_2bet__source_v1": Formula(
            "p638.source_v1:_enhanced_dual_source_v1", groups=2, min_history=100
        ),
        "power_biglotto_exhaustive_audit_3bet": Formula(
            "shared.portable_wave5:_exhaustive_audit_3bet", groups=3, min_history=50
        ),
        "power_biglotto_five_me_5bet": Formula(
            "shared.portable_wave4:_five_me_5bet", groups=5, min_history=30
        ),
        "power_biglotto_gap_pressure_1bet": Formula(
            "p638.wave6:gap_pressure", groups=1, min_history=30
        ),
        "power_biglotto_gemini_phase2_7bet": Formula(
            "shared.portable_wave3:_gemini_phase2_tickets", groups=7, min_history=100
        ),
        "power_biglotto_gemini_v1_2bet__source_v1": Formula(
            "p638.source_v1:_gemini_v1_source_v1", groups=2, min_history=50
        ),
        "power_biglotto_graph_predictor_1bet": Formula(
            "shared.portable_wave3:_graph_predictor_tickets", groups=1, min_history=30
        ),
        "power_biglotto_high_prize_trend_7bet": Formula(
            "shared.portable_wave4:_high_prize_trend_7bet", groups=7, min_history=30
        ),
        "power_biglotto_hot_cooccurrence_1bet": Formula(
            "shared.portable_wave3:_hot_cooccurrence_tickets", groups=1, min_history=30
        ),
        "power_biglotto_hpsb_1bet__source_v1": Formula(
            "p638.source_v1:_hpsb_source_v1", groups=1, min_history=30
        ),
        "power_biglotto_moderate_rank_1bet": Formula(
            "p638.wave6:moderate_rank", groups=1, min_history=30
        ),
        "power_biglotto_mwsc_3bet": Formula(
            "shared.portable_wave5:_mwsc_3bet", groups=3, min_history=30
        ),
        "power_biglotto_mwsc_3bet__source_parity_v1": Formula(
            "shared.spr4_mwsc:source_mwsc_3bet", groups=3, min_history=30
        ),
        "power_biglotto_optimized_ensemble_1bet": Formula(
            "shared.portable_wave4:_optimized_ensemble", groups=1, min_history=30
        ),
        "power_biglotto_p0_echo_2bet": Formula(
            "shared.portable_wave3:_p0_echo_tickets", groups=2, min_history=30
        ),
        "power_biglotto_pure_cold_1bet": Formula("p638.wave6:pure_cold", groups=1, min_history=30),
        "power_biglotto_random_core_satellite_3bet": Formula(
            "shared.portable_wave5:_random_core_satellite", groups=3, min_history=30
        ),
        "power_biglotto_random_zone_split_3bet": Formula(
            "shared.portable_wave5:_random_zone_split", groups=3, min_history=30
        ),
        "power_biglotto_rebound_aware_1bet": Formula(
            "p638.wave6:rebound_aware", groups=1, min_history=30
        ),
        "power_biglotto_short_window_deviation_1bet": Formula(
            "p638.wave6:short_window_deviation", groups=1, min_history=30
        ),
        "power_biglotto_smart_2bet": Formula(
            "shared.portable_wave4:_smart_2bet", groups=2, min_history=30
        ),
        "power_biglotto_tme_3bet": Formula(
            "shared.portable_wave4:_tme_3bet", groups=3, min_history=30
        ),
        "power_biglotto_tme_optimizer_4bet__source_v1": Formula(
            "p638.source_v1:_tme_optimizer_source_v1", groups=4, min_history=30
        ),
        "power_biglotto_two_bet_elite_2bet__source_v1": Formula(
            "p638.source_v1:_two_bet_elite_source_v1", groups=2, min_history=30
        ),
        "power_biglotto_two_bet_optimizer_2bet__source_v1": Formula(
            "p638.source_v1:_two_bet_optimizer_source_v1", groups=2, min_history=30
        ),
        "power_biglotto_two_bet_optimizer_v2_2bet__source_v1": Formula(
            "p638.source_v1:_two_bet_optimizer_v2_source_v1", groups=2, min_history=30
        ),
        "power_biglotto_variant_history_11bet__source_v1": Formula(
            "p638.source_v1:_variant_history_source_v1", groups=11, min_history=30
        ),
        "power_biglotto_zdp_3bet__source_v1": Formula(
            "p638.source_v1:_zdp_source_v1", groups=3, min_history=30
        ),
        "power_biglotto_zone_balance_5bet__source_v1": Formula(
            "p638.source_v1:_zone_balance_five_source_v1", groups=5, min_history=30
        ),
        "power_biglotto_zone_momentum_1bet": Formula(
            "p638.wave6:zone_momentum", groups=1, min_history=30
        ),
        "power_biglotto_zone_split_3bet": Formula(
            "shared.portable_wave4:_zone_split_3bet", groups=3, min_history=30
        ),
        "power_c01_recency_decay_1bet": Formula(
            "p638.wave2:_c01_recency_decay_tickets", groups=1, min_history=30
        ),
        "power_c02_gap_overdue_1bet": Formula(
            "p638.wave2:_c02_gap_overdue_tickets", groups=1, min_history=30
        ),
        "power_c03_pair_centrality_1bet": Formula(
            "p638.wave2:_c03_pair_centrality_tickets", groups=1, min_history=30
        ),
        "power_c04_zone_balanced_1bet": Formula(
            "p638.wave2:_c04_zone_balanced_tickets", groups=1, min_history=500
        ),
        "power_c05_dispersion_match_1bet": Formula(
            "p638.wave2:_c05_dispersion_match_tickets", groups=1, min_history=30
        ),
        "power_c06_regime_cusum_1bet": Formula(
            "p638.wave2:_c06_regime_tickets", groups=1, min_history=30
        ),
        "power_c07_borda_ensemble_1bet": Formula(
            "p638.wave2:_c07_borda_tickets", groups=1, min_history=500
        ),
        "power_fourier_gap_rebound_2bet": Formula(
            "p638.wave2:_fourier_gap_rebound_tickets", groups=2, min_history=100
        ),
        "power_fourier_rhythm_2bet": Formula(
            "shared.p638_wave1:_power_fourier_rhythm_tickets", groups=2, min_history=100
        ),
        "power_fourier_rhythm_2bet__source_parity_v1": Formula(
            "p638.spr4_source_parity:_fourier_rhythm", groups=2, min_history=100
        ),
        "power_lead_lag_2bet": Formula("p638.wave2:_lead_lag_tickets", groups=2, min_history=30),
        "power_lead_lag_2bet__source_parity_v1": Formula(
            "p638.spr4_source_parity:_lead", groups=2, min_history=30
        ),
        "power_momentum_2bet": Formula("p638.wave2:_momentum_tickets", groups=2, min_history=30),
        "power_momentum_2bet__source_parity_v1": Formula(
            "p638.spr4_source_parity:_momentum", groups=2, min_history=30
        ),
        "power_orthogonal_5bet": Formula(
            "shared.p638_wave1:_power_orthogonal_tickets", groups=5, min_history=30
        ),
        "power_orthogonal_5bet__source_parity_v1": Formula(
            "p638.spr4_source_parity:_orthogonal", groups=5, min_history=30
        ),
        "power_precision_3bet": Formula(
            "shared.p638_wave1:_power_precision_tickets", groups=3, min_history=30
        ),
        "power_precision_3bet__source_fft_v1": Formula(
            "p638.source_fft:_power_precision_source_fft_tickets", groups=3, min_history=30
        ),
        "pp3_freqort_4bet": Formula(
            "shared.p638_wave1:_pp3_freqort_tickets", groups=4, min_history=30
        ),
        "pp3_freqort_4bet__source_fft_v1": Formula(
            "p638.source_fft:_pp3_freqort_source_fft_tickets", groups=4, min_history=30
        ),
        "research_power_fixed_best_known_layout_k10_r1": Fixed(10),
        "research_power_fixed_best_known_layout_k11_flr2": Fixed(11, "11-flr2"),
        "research_power_fixed_best_known_layout_k11_r1": Fixed(11),
        "research_power_fixed_best_known_layout_k11_r2": Fixed(11, "11-r2"),
        "research_power_fixed_best_known_layout_k12_flr2": Fixed(12, "12-flr2"),
        "research_power_fixed_best_known_layout_k12_r1": Fixed(12),
        "research_power_fixed_best_known_layout_k12_r2": Fixed(12, "12-r2"),
        "research_power_fixed_best_known_layout_k13_r1": Fixed(13, "13-r1"),
        "research_power_fixed_best_known_layout_k14_r1": Fixed(14, "14-r1"),
        "research_power_fixed_best_known_layout_k15_flr2": Fixed(15, "15-flr2"),
        "research_power_fixed_best_known_layout_k15_r1": Fixed(15, "15-r1"),
        "research_power_fixed_best_known_layout_k16_flr2": Fixed(16, "16-flr2"),
        "research_power_fixed_best_known_layout_k16_r1": Fixed(16, "16-r1"),
        "research_power_fixed_best_known_layout_k17_flr2": Fixed(17, "17-flr2"),
        "research_power_fixed_best_known_layout_k17_r1": Fixed(17, "17-r1"),
        "research_power_fixed_best_known_layout_k18_flr2": Fixed(18, "18-flr2"),
        "research_power_fixed_best_known_layout_k18_r1": Fixed(18, "18-r1"),
        "research_power_fixed_best_known_layout_k19_r1": Fixed(19, "19-r1"),
        "research_power_fixed_best_known_layout_k20_flr2": Fixed(20, "20-flr2"),
        "research_power_fixed_best_known_layout_k20_r1": Fixed(20, "20-r1"),
        "research_power_fixed_best_known_layout_k21_flr3": Fixed(21, "21-flr3"),
        "research_power_fixed_best_known_layout_k22_flr3": Fixed(22, "22-flr3"),
        "research_power_fixed_best_known_layout_k23_flr3": Fixed(23, "23-flr3"),
        "research_power_fixed_best_known_layout_k24_flr3": Fixed(24, "24-flr3"),
        "research_power_fixed_best_known_layout_k6_r1": Fixed(6),
        "research_power_fixed_best_known_layout_k7_r1": Fixed(7),
        "research_power_fixed_best_known_layout_k8_r1": Fixed(8),
        "research_power_fixed_best_known_layout_k9_r1": Fixed(9),
        "zonal_entropy_2bet": Formula(
            "shared.p638_wave1:_zonal_entropy_tickets", groups=2, min_history=30
        ),
    },
    "T539": {
        "539_3bet_orthogonal": Adapter("t539.single_legacy:Daily539Orthogonal3BetAdapter"),
        "acb_1bet": Adapter("t539.single_legacy:Daily539Acb1BetAdapter"),
        "acb_markov_midfreq": Adapter("t539.acb_markov_midfreq:Daily539AcbMarkovMidfreqAdapter"),
        "acb_markov_midfreq_3bet": Adapter(
            "t539.portfolio_phase2:Daily539AcbMarkovMidfreq3BetAdapter"
        ),
        "acb_single_539": Adapter("t539.single_legacy:Daily539AcbSingleAdapter"),
        "daily539_f4cold": Adapter("t539.portfolio_f4cold:Daily539F4ColdAdapter"),
        "daily539_f4cold_3bet": Adapter("t539.portfolio_f4cold:Daily539F4Cold3BetAdapter"),
        "daily539_f4cold_5bet": Adapter("t539.portfolio_f4cold:Daily539F4Cold5BetAdapter"),
        "daily539_markov_cold": Adapter("t539.wave1:Daily539MarkovColdAdapter"),
        "markov_1bet_539": Adapter("t539.single_legacy:Daily539Markov1BetAdapter"),
        "midfreq_acb_2bet": Adapter("t539.portfolio_frequency:Daily539MidfreqAcb2BetAdapter"),
        "midfreq_fourier_2bet": Adapter(
            "t539.portfolio_frequency:Daily539MidfreqFourier2BetAdapter"
        ),
        "p0b_539_3bet_f_cold_fmid": Adapter("t539.fourier4:Daily539P0bFourierColdFmidAdapter"),
        "p0c_539_3bet_f_cold_x2": Adapter("t539.fourier4:Daily539P0cFourierColdX2Adapter"),
        "research_t539_fixed_best_known_layout_k13_r1": Fixed(13),
        "research_t539_fixed_best_known_layout_k14_r1": Fixed(14),
        "research_t539_fixed_best_known_layout_k15_r1": Fixed(15),
        "research_t539_fixed_best_known_layout_k16_flr2": Fixed(16, "16-flr2"),
        "research_t539_fixed_best_known_layout_k16_r1": Fixed(16),
        "research_t539_fixed_best_known_layout_k17_flr2": Fixed(17, "17-flr2"),
        "research_t539_fixed_best_known_layout_k17_r1": Fixed(17),
        "research_t539_fixed_best_known_layout_k18_r1": Fixed(18),
        "research_t539_fixed_best_known_layout_k19_flr2": Fixed(19, "19-flr2"),
        "research_t539_fixed_best_known_layout_k19_r1": Fixed(19),
        "research_t539_fixed_best_known_layout_k20_flr2": Fixed(20, "20-flr2"),
        "research_t539_fixed_best_known_layout_k20_r1": Fixed(20),
        "research_t539_fixed_best_known_layout_k21_flr3": Fixed(21, "21-flr3"),
        "research_t539_fixed_best_known_layout_k22_flr3": Fixed(22, "22-flr3"),
        "research_t539_fixed_best_known_layout_k23_flr3": Fixed(23, "23-flr3"),
        "research_t539_fixed_best_known_layout_k24_flr3": Fixed(24, "24-flr3"),
        "research_t539_fixed_best_known_layout_k6_r1": Fixed(6),
        "research_t539_fixed_best_known_layout_k8_r1": Fixed(8),
        "research_t539_fixed_best_known_layout_k9_r1": Fixed(9),
        "t539_biglotto_asm_3bet": Formula(
            "shared.portable_wave5:_asm_3bet", groups=3, min_history=1
        ),
        "t539_biglotto_asm_3bet_sourcefix": Formula(
            "t539.source_parity_extra:source_asm", groups=3, min_history=1
        ),
        "t539_biglotto_attention_replay_1bet": Formula(
            "shared.portable_wave3:_attention_replay_tickets", groups=1, min_history=1
        ),
        "t539_biglotto_auto_optimizer_alpha_25bet": Formula(
            "shared.portable_wave4:_auto_optimizer_25bet", groups=25, min_history=1
        ),
        "t539_biglotto_auto_optimizer_alpha_25bet_sourcefix": Formula(
            "t539.source_parity_zone:source_auto_optimizer_portfolio", groups=25, min_history=1
        ),
        "t539_biglotto_backtest_10bet": Formula(
            "shared.portable_wave4:_backtest_10bet", groups=10, min_history=1
        ),
        "t539_biglotto_cag_3bet": Formula(
            "shared.portable_wave5:_cag_3bet", groups=3, min_history=1
        ),
        "t539_biglotto_cag_3bet_sourcefix": Formula(
            "t539.source_parity_extra:source_cag", groups=3, min_history=1
        ),
        "t539_biglotto_cold_hunter_1bet": Adapter(
            "t539.b649_batch15:Daily539BigLottoColdHunterAdapter"
        ),
        "t539_biglotto_core_satellite_12bet": Formula(
            "shared.portable_wave4:_core_satellite_12bet", groups=12, min_history=1
        ),
        "t539_biglotto_deviation_2bet": Formula(
            "shared.portable_wave3:_deviation_tickets", groups=2, min_history=100
        ),
        "t539_biglotto_diversified_ensemble_v6_3bet": Formula(
            "shared.portable_wave5:_diversified_ensemble_v6", groups=3, min_history=1
        ),
        "t539_biglotto_diversified_ensemble_v6_3bet_sourcefix": Formula(
            "t539.source_parity_last:source_diversified", groups=3, min_history=1
        ),
        "t539_biglotto_dm_dms_2bet": Adapter("t539.b649_batch15:Daily539BigLottoDmDmsAdapter"),
        "t539_biglotto_dm_dms_2bet_sourcefix": Formula(
            "t539.source_parity_extra:source_dm_dms", groups=2, min_history=1
        ),
        "t539_biglotto_dms_1bet": Adapter("t539.b649_batch15:Daily539BigLottoDmsAdapter"),
        "t539_biglotto_dms_1bet_sourcefix": Formula(
            "t539.source_parity_extra:source_dms_solo", groups=1, min_history=1
        ),
        "t539_biglotto_dms_3bet": Formula(
            "shared.portable_wave5:_dms_3bet", groups=3, min_history=20
        ),
        "t539_biglotto_dms_3bet_sourcefix": Formula(
            "t539.source_parity_extra:source_dms", groups=3, min_history=20
        ),
        "t539_biglotto_dynamic_frequency_1bet": Formula(
            "shared.portable_wave3:_dynamic_frequency_tickets", groups=1, min_history=200
        ),
        "t539_biglotto_echo_2bet": Formula(
            "shared.portable_wave4:_echo_2bet", groups=2, min_history=1
        ),
        "t539_biglotto_elite_7bet": Formula(
            "shared.portable_wave4:_elite_7bet", groups=7, min_history=1
        ),
        "t539_biglotto_enhanced_dual_2bet": Formula(
            "shared.portable_wave5:_enhanced_dual_2bet", groups=2, min_history=100
        ),
        "t539_biglotto_enhanced_dual_2bet_sourcefix": Formula(
            "t539.source_parity_extra:source_enhanced_dual", groups=2, min_history=100
        ),
        "t539_biglotto_exhaustive_audit_3bet": Formula(
            "shared.portable_wave5:_exhaustive_audit_3bet", groups=3, min_history=50
        ),
        "t539_biglotto_five_me_5bet": Formula(
            "shared.portable_wave4:_five_me_5bet", groups=5, min_history=1
        ),
        "t539_biglotto_gap_pressure_1bet": Adapter(
            "t539.b649_batch15:Daily539BigLottoGapPressureAdapter"
        ),
        "t539_biglotto_gemini_phase2_7bet": Formula(
            "shared.portable_wave3:_gemini_phase2_tickets", groups=7, min_history=100
        ),
        "t539_biglotto_gemini_phase2_7bet_sourcefix": Formula(
            "t539.source_parity_extra:source_phase2", groups=7, min_history=100
        ),
        "t539_biglotto_gemini_v1_2bet": Formula(
            "shared.portable_wave4:_gemini_v1_2bet", groups=2, min_history=50
        ),
        "t539_biglotto_gemini_v1_2bet_sourcefix": Formula(
            "t539.source_parity_extra:source_gemini_v1", groups=2, min_history=50
        ),
        "t539_biglotto_graph_predictor_1bet": Formula(
            "shared.portable_wave3:_graph_predictor_tickets", groups=1, min_history=1
        ),
        "t539_biglotto_high_prize_trend_7bet": Formula(
            "shared.portable_wave4:_high_prize_trend_7bet", groups=7, min_history=1
        ),
        "t539_biglotto_hot_cooccurrence_1bet": Formula(
            "shared.portable_wave3:_hot_cooccurrence_tickets", groups=1, min_history=1
        ),
        "t539_biglotto_hpsb_1bet": Formula(
            "shared.portable_wave5:_hpsb_1bet", groups=1, min_history=1
        ),
        "t539_biglotto_hpsb_1bet_sourcefix": Formula(
            "t539.source_parity_extra:source_hpsb", groups=1, min_history=1
        ),
        "t539_biglotto_moderate_rank_1bet": Adapter(
            "t539.b649_batch15:Daily539BigLottoModerateRankAdapter"
        ),
        "t539_biglotto_must_hit_top6_1bet": Formula(
            "shared.portable_wave3:_must_hit_top6_tickets", groups=1, min_history=50
        ),
        "t539_biglotto_mwsc_3bet": Formula(
            "shared.portable_wave5:_mwsc_3bet", groups=3, min_history=1
        ),
        "t539_biglotto_mwsc_3bet__source_parity_v1": Formula(
            "shared.spr4_mwsc:source_mwsc_3bet", groups=3, min_history=10
        ),
        "t539_biglotto_optimized_ensemble_1bet": Formula(
            "shared.portable_wave4:_optimized_ensemble", groups=1, min_history=1
        ),
        "t539_biglotto_p0_echo_2bet": Formula(
            "shared.portable_wave3:_p0_echo_tickets", groups=2, min_history=1
        ),
        "t539_biglotto_pure_cold_1bet": Adapter(
            "t539.b649_batch15:Daily539BigLottoPureColdAdapter"
        ),
        "t539_biglotto_random_core_satellite_3bet": Formula(
            "shared.portable_wave5:_random_core_satellite", groups=3, min_history=1
        ),
        "t539_biglotto_random_zone_split_3bet": Formula(
            "shared.portable_wave5:_random_zone_split", groups=3, min_history=1
        ),
        "t539_biglotto_rebound_aware_1bet": Adapter(
            "t539.b649_batch15:Daily539BigLottoReboundAwareAdapter"
        ),
        "t539_biglotto_short_window_deviation_1bet": Adapter(
            "t539.b649_batch15:Daily539BigLottoShortWindowDeviationAdapter"
        ),
        "t539_biglotto_smart_2bet": Formula(
            "shared.portable_wave4:_smart_2bet", groups=2, min_history=1
        ),
        "t539_biglotto_tme_3bet": Formula(
            "shared.portable_wave4:_tme_3bet", groups=3, min_history=1
        ),
        "t539_biglotto_tme_optimizer_4bet": Formula(
            "shared.portable_wave4:_tme_optimizer", groups=4, min_history=1
        ),
        "t539_biglotto_tme_optimizer_4bet_sourcefix": Formula(
            "t539.source_parity_extra:source_tme_optimizer", groups=4, min_history=1
        ),
        "t539_biglotto_two_bet_elite_2bet": Formula(
            "shared.portable_wave4:_two_bet_elite", groups=2, min_history=1
        ),
        "t539_biglotto_two_bet_elite_2bet_sourcefix": Formula(
            "t539.source_parity_extra:source_elite", groups=2, min_history=1
        ),
        "t539_biglotto_two_bet_final_2bet": Formula(
            "shared.portable_wave4:_two_bet_final", groups=2, min_history=1
        ),
        "t539_biglotto_two_bet_final_2bet_sourcefix": Formula(
            "t539.source_parity_extra:source_optimizer_final", groups=2, min_history=1
        ),
        "t539_biglotto_two_bet_optimizer_2bet": Formula(
            "shared.portable_wave4:_two_bet_optimizer", groups=2, min_history=1
        ),
        "t539_biglotto_two_bet_optimizer_2bet_sourcefix": Formula(
            "t539.source_parity_extra:source_gemini_v1", groups=2, min_history=1
        ),
        "t539_biglotto_two_bet_optimizer_v2_2bet": Formula(
            "shared.portable_wave4:_two_bet_optimizer_v2", groups=2, min_history=1
        ),
        "t539_biglotto_two_bet_optimizer_v2_2bet_sourcefix": Formula(
            "t539.source_parity_extra:source_optimizer_v2", groups=2, min_history=1
        ),
        "t539_biglotto_variant_history_11bet": Formula(
            "shared.portable_wave4:_variant_history_11bet", groups=11, min_history=20
        ),
        "t539_biglotto_variant_history_11bet_sourcefix": Formula(
            "t539.source_parity_extra:source_variant_history", groups=11, min_history=20
        ),
        "t539_biglotto_zdp_3bet": Formula(
            "shared.portable_wave5:_zdp_3bet", groups=3, min_history=1
        ),
        "t539_biglotto_zdp_3bet_sourcefix": Formula(
            "t539.source_parity_last:source_zdp", groups=3, min_history=1
        ),
        "t539_biglotto_zone_balance_5bet": Formula(
            "shared.portable_wave3:_zone_balance_tickets", groups=5, min_history=1
        ),
        "t539_biglotto_zone_balance_5bet_sourcefix": Formula(
            "t539.source_parity_zone:source_zone_balance_portfolio", groups=5, min_history=1
        ),
        "t539_biglotto_zone_momentum_1bet": Adapter(
            "t539.b649_batch15:Daily539BigLottoZoneMomentumAdapter"
        ),
        "t539_biglotto_zone_split_3bet": Formula(
            "shared.portable_wave4:_zone_split_3bet", groups=3, min_history=1
        ),
        "zone_gap_3bet_539": Adapter("t539.zone_gap:Daily539ZoneGap3BetAdapter"),
    },
}

# 原始程式把期次由新到舊傳進演算法的策略，期序修正版要照樣傳。
NEWEST_FIRST = {
    "biglotto__3bet_optimizer__2835d6cb20c5__rank_successor",
    "legacy_biglotto__biglotto_2bet_final__7eaedb330a07",
    "legacy_biglotto__biglotto_2bet_optimizer__898ac9e38876",
    "legacy_biglotto__biglotto_2bet_optimizer_v2__783226366ac3",
    "legacy_biglotto__biglotto_3bet_optimizer__2835d6cb20c5",
    "legacy_biglotto__predict_biglotto_115000007_2bets__3dc7842c0511",
    "legacy_biglotto__verify_gemini_2bet_claim__d5ca233aa776",
    "legacy_biglotto__verify_gemini_3bet_claim__05734b9e2afe",
}

# 結構版在原本的排法已經一樣好時保留原組合的策略；其餘一律換成已知最好的排法。
KEEP_IF_EQUAL = {
    "legacy_biglotto__auto_discovery_biglotto__06bcb164db84",
    "legacy_biglotto__auto_optimizer_alpha__7eaa9572e384",
    "legacy_biglotto__covering_strategy_research__214ecc206fc9",
}

# 結構版只重排母策略原有號碼的策略（P638 的第二區維持不變），不換成已知最好的排法。
PRESERVE_NUMBERS = {
    "lag_reversion_2bet__source_parity_v1",
    "power_apriori_2bet__source_parity_v1",
    "power_biglotto_mwsc_3bet__source_parity_v1",
    "power_fourier_rhythm_2bet__source_parity_v1",
    "power_lead_lag_2bet__source_parity_v1",
    "power_momentum_2bet__source_parity_v1",
    "power_orthogonal_5bet__source_parity_v1",
    "t539_biglotto_mwsc_3bet__source_parity_v1",
}

# 舊系統登記過、還沒有結果的策略。資料庫裡沒有的話，補算時會先登記並啟用。
ADDED: dict[str, tuple[str, ...]] = {
    "B649": (
        "b649_11_stream_equal_weight_number_consensus_v1",
        "biglotto__test_4bet_dcb__3c7e3e661ad8__rank_successor",
        "biglotto__test_4bet_dcb__3c7e3e661ad8__rank_successor_layout",
        "legacy_biglotto__anti_consensus_strategy__a454ddd26cef__source_parity_v1",
        "legacy_biglotto__anti_consensus_strategy__a454ddd26cef__source_parity_v1_layout",
        "legacy_biglotto__backtest_apriori__2abb53765703__source_parity_v1",
        "legacy_biglotto__backtest_apriori__2abb53765703__source_parity_v1_layout",
        "legacy_biglotto__backtest_biglotto_portfolio__0b8100ce7ac8_layout",
        "legacy_biglotto__backtest_cluster_pivot_biglotto__b28957a6433e_layout",
        "legacy_biglotto__backtest_diversified_2bet__78b1d5f5121c_layout",
        "legacy_biglotto__backtest_moderate_selection__ab873585689f_layout",
        "legacy_biglotto__backtest_sum_constraint__acb3b118300d__source_order_v1",
        "legacy_biglotto__biglotto_diversified_ensemble_v6__8caaac8fcb5d__source_parity_v1",
        "legacy_biglotto__biglotto_diversified_ensemble_v6__8caaac8fcb5d__source_parity_v1_layout",
        "legacy_biglotto__covering_strategy_research__214ecc206fc9__source_order_v1",
        "legacy_biglotto__covering_strategy_research__214ecc206fc9__source_order_v1_layout",
        "legacy_biglotto__exhaustive_nbet_benchmark__7e19a8676bfd_layout",
        "legacy_biglotto__feasibility_benchmark_biglotto__793823a0c3f8_layout",
        "legacy_biglotto__frontend_auto_optimize_strategy__a121d28125c6__source_parity_v1",
        "legacy_biglotto__frontend_auto_optimize_strategy__a121d28125c6__source_parity_v1_layout",
        "legacy_biglotto__frontend_unified_ensemble_combined__8f1183a9d8a7__source_parity_v1",
        "legacy_biglotto__frontend_unified_ensemble_combined__8f1183a9d8a7__source_parity_v1_layout",
        "legacy_biglotto__optimized_ensemble__e05e0fde22d7__source_parity_v1",
        "legacy_biglotto__optimized_ensemble__e05e0fde22d7__source_parity_v1_layout",
        "legacy_biglotto__research_variant_history__149648f9fffc__source_order_v1_layout",
        "legacy_biglotto__verify_gemini_3bet_claim__05734b9e2afe__source_order_v1_layout",
        "research_biglotto_eh03_k5_saved_portfolio_gate_v1",
        "research_biglotto_eh06_k5_event_kernel_gate_v1",
        "research_biglotto_eh07_k5_nvar_gate_v1",
        "research_biglotto_eh08_k5_h0_persistence_gate_v1",
        "research_biglotto_eh11_k5_saved_portfolio_gate_v1",
        "research_biglotto_eh12_k5_saved_portfolio_gate_v1",
        "research_biglotto_eh15_k5_changepoint_gate_v1",
        "research_biglotto_fixed_best_known_layout_k11_r1",
        "research_biglotto_fixed_best_known_layout_k12_r1",
        "research_biglotto_fixed_best_known_layout_k13_r1",
        "research_biglotto_fixed_best_known_layout_k14_r1",
        "research_biglotto_fixed_best_known_layout_k15_r1",
        "research_biglotto_fixed_best_known_layout_k16_r1",
        "research_biglotto_fixed_best_known_layout_k17_r1",
        "research_biglotto_fixed_best_known_layout_k18_r1",
        "research_biglotto_fixed_best_known_layout_k19_r1",
        "research_biglotto_fixed_best_known_layout_k20_r1",
        "research_biglotto_fixed_best_known_layout_k21_flr5",
        "research_biglotto_fixed_best_known_layout_k22_flr5",
        "research_biglotto_fixed_best_known_layout_k22_r4",
        "research_biglotto_fixed_best_known_layout_k23_flr5",
        "research_biglotto_fixed_best_known_layout_k23_r4",
        "research_biglotto_fixed_best_known_layout_k24_r4",
        "research_biglotto_fixed_best_known_layout_k25_flr6",
        "research_biglotto_fixed_best_known_layout_k26_flr5",
        "research_biglotto_fixed_best_known_layout_k26_r4",
        "research_biglotto_fixed_best_known_layout_k27_flr5",
        "research_biglotto_fixed_best_known_layout_k27_r4",
        "research_biglotto_fixed_best_known_layout_k28_flr5",
        "research_biglotto_fixed_best_known_layout_k28_r4",
        "research_biglotto_fixed_best_known_layout_k29_flr5",
        "research_biglotto_fixed_best_known_layout_k29_r4",
        "research_biglotto_fixed_best_known_layout_k30_flr5",
        "research_biglotto_fixed_best_known_layout_k30_r4",
        "research_biglotto_fixed_best_known_layout_k31_r4",
        "research_biglotto_fixed_best_known_layout_k32_r4",
        "research_biglotto_fixed_best_known_layout_k33_r4",
        "research_biglotto_fixed_best_known_layout_k34_r4",
        "research_biglotto_fixed_best_known_layout_k35_flr6",
        "research_biglotto_fixed_best_known_layout_k36_r4",
        "research_biglotto_fixed_best_known_layout_k37_r4",
        "research_biglotto_fixed_best_known_layout_k38_r4",
        "research_biglotto_fixed_best_known_layout_k39_r4",
        "research_biglotto_fixed_best_known_layout_k40_flr6",
        "research_biglotto_fixed_best_known_layout_k40_r4",
        "research_biglotto_fixed_best_known_layout_k41_r3",
        "research_biglotto_fixed_best_known_layout_k41_r5",
        "research_biglotto_fixed_best_known_layout_k42_r4",
        "research_biglotto_fixed_best_known_layout_k42_r5",
        "research_biglotto_fixed_best_known_layout_k43_r4",
        "research_biglotto_fixed_best_known_layout_k44_r4",
        "research_biglotto_fixed_best_known_layout_k44_r5",
        "research_biglotto_fixed_best_known_layout_k45_flr5",
        "research_biglotto_fixed_best_known_layout_k45_r4",
        "research_biglotto_fixed_best_known_layout_k46_r4",
        "research_biglotto_fixed_best_known_layout_k47_r4",
        "research_biglotto_fixed_best_known_layout_k48_r4",
        "research_biglotto_fixed_best_known_layout_k49_r3",
        "research_biglotto_fixed_best_known_layout_k50_flr5",
        "research_biglotto_fixed_best_known_layout_k50_r4",
        "research_biglotto_fixed_best_known_layout_k51_r4",
        "research_biglotto_fixed_best_known_layout_k52_r4",
        "research_biglotto_fixed_best_known_layout_k53_r4",
        "research_biglotto_fixed_best_known_layout_k54_flr6",
        "research_biglotto_fixed_best_known_layout_k54_r4",
        "research_biglotto_fixed_best_known_layout_k55_r5",
        "research_biglotto_fixed_best_known_layout_k56_r5",
        "research_biglotto_fixed_best_known_layout_k57_r5",
        "research_biglotto_fixed_best_known_layout_k58_r5",
        "research_biglotto_fixed_best_known_layout_k59_r5",
        "research_biglotto_fixed_best_known_layout_k60_r5",
        "research_biglotto_fixed_best_known_layout_k61_r5",
        "research_biglotto_fixed_best_known_layout_k62_r5",
        "research_biglotto_fixed_best_known_layout_k63_r5",
        "research_biglotto_fixed_best_known_layout_k64_r5",
        "research_biglotto_fixed_best_known_layout_k65_r5",
        "research_biglotto_fixed_best_known_layout_k66_r5",
        "research_biglotto_fixed_best_known_layout_k67_r5",
        "research_biglotto_fixed_best_known_layout_k68_r5",
        "research_biglotto_fixed_best_known_layout_k69_r5",
        "research_biglotto_fixed_best_known_layout_k70_r5",
        "research_biglotto_fixed_best_known_layout_k9_r1",
        "research_biglotto_fixed_r3_control_k25_flr6",
        "research_biglotto_fixed_r3_control_k35_flr6",
        "research_biglotto_fixed_r3_control_k40_flr6",
        "research_biglotto_fixed_r3_control_k54_flr6",
        "research_cwmc_borda10_interleaved_tail_k5_r8",
        "research_cwmc_consensus_borda10_ascending_k5_r6",
        "research_cwmc_consensus_borda10_ranked_k5_r6",
        "research_cwmc_rank30_interleaved_tail_k5_r6",
        "research_cwmc_uniform_pool14_exchange_k5_r3_layout",
        "research_cwmc_uniform_pool15_exchange_k5_r3_layout",
        "research_cwmc_weighted_pool14_exchange_k5_r3_layout",
        "research_cwmc_weighted_pool15_exchange_k5_r3_layout",
        "research_k5_switch_r9_orthogonal_quick_251",
        "research_k5_switch_r9_orthogonal_quick_251_layout",
    ),
    "P638": (
        "lag_reversion_2bet__source_parity_v1",
        "lag_reversion_2bet__source_parity_v1__best_layout_v1",
        "lag_reversion_2bet__source_parity_v1_layout",
        "power_apriori_2bet__source_parity_v1",
        "power_apriori_2bet__source_parity_v1__best_layout_v1",
        "power_apriori_2bet__source_parity_v1_layout",
        "power_biglotto_asm_3bet__source_v1",
        "power_biglotto_asm_3bet__source_v1_layout",
        "power_biglotto_auto_optimizer_alpha_25bet__source_v1",
        "power_biglotto_auto_optimizer_alpha_25bet__source_v1_layout",
        "power_biglotto_backtest_10bet",
        "power_biglotto_cag_3bet__source_v1",
        "power_biglotto_cag_3bet__source_v1_layout",
        "power_biglotto_cold_hunter_1bet",
        "power_biglotto_deviation_2bet",
        "power_biglotto_diversified_ensemble_v6_3bet",
        "power_biglotto_dm_dms_2bet__source_v1",
        "power_biglotto_dm_dms_2bet__source_v1_layout",
        "power_biglotto_dms_1bet__source_v1",
        "power_biglotto_dms_3bet__source_v1",
        "power_biglotto_dms_3bet__source_v1_layout",
        "power_biglotto_dynamic_frequency_1bet",
        "power_biglotto_echo_2bet",
        "power_biglotto_elite_7bet",
        "power_biglotto_enhanced_dual_2bet__source_v1",
        "power_biglotto_enhanced_dual_2bet__source_v1_layout",
        "power_biglotto_exhaustive_audit_3bet",
        "power_biglotto_five_me_5bet",
        "power_biglotto_gap_pressure_1bet",
        "power_biglotto_gemini_phase2_7bet",
        "power_biglotto_gemini_v1_2bet__source_v1",
        "power_biglotto_gemini_v1_2bet__source_v1_layout",
        "power_biglotto_graph_predictor_1bet",
        "power_biglotto_hot_cooccurrence_1bet",
        "power_biglotto_hpsb_1bet__source_v1",
        "power_biglotto_moderate_rank_1bet",
        "power_biglotto_mwsc_3bet",
        "power_biglotto_mwsc_3bet__source_parity_v1",
        "power_biglotto_mwsc_3bet__source_parity_v1__best_layout_v1",
        "power_biglotto_mwsc_3bet__source_parity_v1_layout",
        "power_biglotto_optimized_ensemble_1bet",
        "power_biglotto_p0_echo_2bet",
        "power_biglotto_pure_cold_1bet",
        "power_biglotto_random_core_satellite_3bet",
        "power_biglotto_random_zone_split_3bet",
        "power_biglotto_rebound_aware_1bet",
        "power_biglotto_short_window_deviation_1bet",
        "power_biglotto_smart_2bet",
        "power_biglotto_tme_3bet",
        "power_biglotto_tme_optimizer_4bet__source_v1",
        "power_biglotto_tme_optimizer_4bet__source_v1_layout",
        "power_biglotto_two_bet_elite_2bet__source_v1",
        "power_biglotto_two_bet_elite_2bet__source_v1_layout",
        "power_biglotto_two_bet_optimizer_2bet__source_v1",
        "power_biglotto_two_bet_optimizer_2bet__source_v1_layout",
        "power_biglotto_two_bet_optimizer_v2_2bet__source_v1",
        "power_biglotto_two_bet_optimizer_v2_2bet__source_v1_layout",
        "power_biglotto_variant_history_11bet__source_v1",
        "power_biglotto_variant_history_11bet__source_v1_layout",
        "power_biglotto_zdp_3bet__source_v1",
        "power_biglotto_zdp_3bet__source_v1_layout",
        "power_biglotto_zone_balance_5bet__source_v1",
        "power_biglotto_zone_balance_5bet__source_v1_layout",
        "power_biglotto_zone_momentum_1bet",
        "power_biglotto_zone_split_3bet",
        "power_fourier_rhythm_2bet__source_parity_v1",
        "power_fourier_rhythm_2bet__source_parity_v1__best_layout_v1",
        "power_fourier_rhythm_2bet__source_parity_v1_layout",
        "power_lead_lag_2bet__source_parity_v1",
        "power_lead_lag_2bet__source_parity_v1__best_layout_v1",
        "power_lead_lag_2bet__source_parity_v1_layout",
        "power_momentum_2bet__source_parity_v1",
        "power_momentum_2bet__source_parity_v1__best_layout_v1",
        "power_momentum_2bet__source_parity_v1_layout",
        "power_orthogonal_5bet__source_parity_v1",
        "power_orthogonal_5bet__source_parity_v1__best_layout_v1",
        "power_orthogonal_5bet__source_parity_v1_layout",
        "research_power_fixed_best_known_layout_k11_flr2",
        "research_power_fixed_best_known_layout_k11_r2",
        "research_power_fixed_best_known_layout_k12_flr2",
        "research_power_fixed_best_known_layout_k12_r2",
        "research_power_fixed_best_known_layout_k13_r1",
        "research_power_fixed_best_known_layout_k14_r1",
        "research_power_fixed_best_known_layout_k15_flr2",
        "research_power_fixed_best_known_layout_k15_r1",
        "research_power_fixed_best_known_layout_k16_flr2",
        "research_power_fixed_best_known_layout_k16_r1",
        "research_power_fixed_best_known_layout_k17_flr2",
        "research_power_fixed_best_known_layout_k17_r1",
        "research_power_fixed_best_known_layout_k18_flr2",
        "research_power_fixed_best_known_layout_k18_r1",
        "research_power_fixed_best_known_layout_k19_r1",
        "research_power_fixed_best_known_layout_k20_flr2",
        "research_power_fixed_best_known_layout_k20_r1",
        "research_power_fixed_best_known_layout_k21_flr3",
        "research_power_fixed_best_known_layout_k22_flr3",
        "research_power_fixed_best_known_layout_k23_flr3",
        "research_power_fixed_best_known_layout_k24_flr3",
    ),
    "T539": (
        "research_t539_fixed_best_known_layout_k13_r1",
        "research_t539_fixed_best_known_layout_k14_r1",
        "research_t539_fixed_best_known_layout_k15_r1",
        "research_t539_fixed_best_known_layout_k16_flr2",
        "research_t539_fixed_best_known_layout_k16_r1",
        "research_t539_fixed_best_known_layout_k17_flr2",
        "research_t539_fixed_best_known_layout_k17_r1",
        "research_t539_fixed_best_known_layout_k18_r1",
        "research_t539_fixed_best_known_layout_k19_flr2",
        "research_t539_fixed_best_known_layout_k19_r1",
        "research_t539_fixed_best_known_layout_k20_flr2",
        "research_t539_fixed_best_known_layout_k20_r1",
        "research_t539_fixed_best_known_layout_k21_flr3",
        "research_t539_fixed_best_known_layout_k22_flr3",
        "research_t539_fixed_best_known_layout_k23_flr3",
        "research_t539_fixed_best_known_layout_k24_flr3",
        "t539_biglotto_asm_3bet_sourcefix",
        "t539_biglotto_asm_3bet_sourcefix_layout",
        "t539_biglotto_auto_optimizer_alpha_25bet_sourcefix",
        "t539_biglotto_auto_optimizer_alpha_25bet_sourcefix_layout",
        "t539_biglotto_cag_3bet_sourcefix",
        "t539_biglotto_cag_3bet_sourcefix_layout",
        "t539_biglotto_diversified_ensemble_v6_3bet_sourcefix",
        "t539_biglotto_diversified_ensemble_v6_3bet_sourcefix_layout",
        "t539_biglotto_dm_dms_2bet_sourcefix",
        "t539_biglotto_dm_dms_2bet_sourcefix_layout",
        "t539_biglotto_dms_1bet_sourcefix",
        "t539_biglotto_dms_1bet_sourcefix_layout",
        "t539_biglotto_dms_3bet_sourcefix",
        "t539_biglotto_dms_3bet_sourcefix_layout",
        "t539_biglotto_enhanced_dual_2bet_sourcefix",
        "t539_biglotto_enhanced_dual_2bet_sourcefix_layout",
        "t539_biglotto_gemini_phase2_7bet_sourcefix",
        "t539_biglotto_gemini_phase2_7bet_sourcefix_layout",
        "t539_biglotto_gemini_v1_2bet_sourcefix",
        "t539_biglotto_gemini_v1_2bet_sourcefix_layout",
        "t539_biglotto_hpsb_1bet_sourcefix",
        "t539_biglotto_hpsb_1bet_sourcefix_layout",
        "t539_biglotto_mwsc_3bet__source_parity_v1",
        "t539_biglotto_mwsc_3bet__source_parity_v1__best_layout_v1",
        "t539_biglotto_mwsc_3bet__source_parity_v1_layout",
        "t539_biglotto_random_core_satellite_3bet_layout",
        "t539_biglotto_random_zone_split_3bet_layout",
        "t539_biglotto_tme_optimizer_4bet_sourcefix",
        "t539_biglotto_tme_optimizer_4bet_sourcefix_layout",
        "t539_biglotto_two_bet_elite_2bet_sourcefix",
        "t539_biglotto_two_bet_elite_2bet_sourcefix_layout",
        "t539_biglotto_two_bet_final_2bet_sourcefix",
        "t539_biglotto_two_bet_final_2bet_sourcefix_layout",
        "t539_biglotto_two_bet_optimizer_2bet_sourcefix",
        "t539_biglotto_two_bet_optimizer_2bet_sourcefix_layout",
        "t539_biglotto_two_bet_optimizer_v2_2bet_sourcefix",
        "t539_biglotto_two_bet_optimizer_v2_2bet_sourcefix_layout",
        "t539_biglotto_variant_history_11bet_sourcefix",
        "t539_biglotto_variant_history_11bet_sourcefix_layout",
        "t539_biglotto_zdp_3bet_sourcefix",
        "t539_biglotto_zdp_3bet_sourcefix_layout",
        "t539_biglotto_zone_balance_5bet_sourcefix",
        "t539_biglotto_zone_balance_5bet_sourcefix_layout",
    ),
}
