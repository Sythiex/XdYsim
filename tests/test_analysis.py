from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from xdysim.engine import (
    ALL_SKILL_RANKS,
    Armor,
    Combatant,
    CombatProfile,
    CombatState,
    InjuryTrack,
    all_dice_pools,
    apply_injury,
    distribution_for_rank,
    distribution_for_rank_with_advantage,
    opposed_metric_matrices,
    opposed_roll,
    resolve_martial_attack,
    static_check,
)
from xdysim.engine.analysis import _resolve_roll
from xdysim.engine.combat import InjurySeverity
from xdysim.engine.models import SkillRank

REFERENCE_DATA = json.loads(
    (Path(__file__).parent / "data" / "spreadsheet_reference.json").read_text()
)
RANK_STRATEGY = st.integers(min_value=1, max_value=6).map(SkillRank)

# Counts for scores 1, 2, ... from an independent enumeration of all face combinations.
# For each combination, try each die as the base, add the other maxed dice, and keep
# the greatest total. This also awards the bonus when a maxed die ties a larger die.
RANK_OUTCOME_COUNTS = {
    SkillRank.ONE: (1, 1, 1, 1),
    SkillRank.TWO: (1, 3, 5, 6, 4, 4, 1),
    SkillRank.THREE: (1, 7, 19, 30, 34, 39, 28, 24, 9, 1),
    SkillRank.FOUR: (1, 15, 65, 138, 220, 301, 308, 325, 245, 198, 87, 16, 1),
    SkillRank.FIVE: (1, 31, 211, 606, 1282, 2109, 2758, 3417, 3369, 3371, 2598,
                     2047, 983, 231, 25, 1),
    SkillRank.SIX: (1, 63, 665, 2586, 7084, 14041, 22568, 32401, 38633, 44745, 43156,
                    41760, 32571, 25323, 23289, 23050, 23040, 23040, 23040, 23040,
                    12645, 3516, 506, 36, 1),
}


def test_pool_catalog_matches_expected_labels() -> None:
    assert [pool.label for pool in all_dice_pools()] == REFERENCE_DATA["labels"]


@pytest.mark.parametrize("rank", ALL_SKILL_RANKS)
def test_distribution_probability_mass_sums_to_one(rank: SkillRank) -> None:
    distribution = distribution_for_rank(rank)
    assert sum(distribution.pmf.values(), start=Fraction()) == Fraction(1, 1)


@pytest.mark.parametrize("rank", ALL_SKILL_RANKS)
@pytest.mark.parametrize("modifier", [-40, -3, 0, 3, 40])
def test_shifted_distribution_preserves_probability_mass(
    rank: SkillRank,
    modifier: int,
) -> None:
    distribution = distribution_for_rank(rank)
    shifted = distribution.shifted(modifier)

    assert sum(shifted.pmf.values(), start=Fraction()) == Fraction(1, 1)
    assert shifted.ordered_pmf == tuple(
        (result + modifier, probability)
        for result, probability in distribution.ordered_pmf
    )


@pytest.mark.parametrize(
    ("rank", "rolls", "score"),
    [
        (SkillRank.ONE, (4,), 4),
        (SkillRank.TWO, (4, 4), 5),
        (SkillRank.TWO, (4, 3), 4),
        (SkillRank.TWO, (3, 3), 3),
        (SkillRank.TWO, (4, 5), 6),
        (SkillRank.THREE, (4, 6, 6), 8),
        (SkillRank.THREE, (4, 4, 4), 5),
    ],
)
def test_score_kept_dice(rank: SkillRank, rolls: tuple[int, ...], score: int) -> None:
    assert _resolve_roll(rolls, rank.dice) == score
    assert _resolve_roll(rolls[::-1], rank.dice[::-1]) == score


@pytest.mark.parametrize("rank", ALL_SKILL_RANKS)
def test_distribution_matches_exact_outcome_counts(rank: SkillRank) -> None:
    counts = RANK_OUTCOME_COUNTS[rank]
    total = sum(counts)
    distribution = distribution_for_rank(rank)
    assert distribution.pmf == {
        score: Fraction(count, total) for score, count in enumerate(counts, start=1)
    }


def test_advantage_zero_distribution_matches_base_distribution() -> None:
    for rank in ALL_SKILL_RANKS:
        assert distribution_for_rank_with_advantage(rank).pmf == distribution_for_rank(rank).pmf
        assert distribution_for_rank_with_advantage(rank, advantage_disadvantage=0).pmf == (
            distribution_for_rank(rank).pmf
        )


def test_rank_one_advantage_distribution_matches_known_profile() -> None:
    distribution = distribution_for_rank_with_advantage(SkillRank.ONE, advantage_disadvantage=1)

    assert distribution.pmf == {
        1: Fraction(1, 16),
        2: Fraction(3, 16),
        3: Fraction(5, 16),
        4: Fraction(7, 16),
    }


def test_rank_one_disadvantage_distribution_matches_known_profile() -> None:
    distribution = distribution_for_rank_with_advantage(SkillRank.ONE, advantage_disadvantage=-1)

    assert distribution.pmf == {
        1: Fraction(7, 16),
        2: Fraction(5, 16),
        3: Fraction(3, 16),
        4: Fraction(1, 16),
    }


@pytest.mark.parametrize(
    ("advantage_disadvantage", "expected_pmf"),
    [
        (
            1,
            {
                1: Fraction(1, 144),
                2: Fraction(7, 144),
                3: Fraction(19, 144),
                4: Fraction(30, 144),
                5: Fraction(34, 144),
                6: Fraction(7, 24),
                7: Fraction(11, 144),
            },
        ),
        (
            -1,
            {
                1: Fraction(11, 144),
                2: Fraction(29, 144),
                3: Fraction(41, 144),
                4: Fraction(42, 144),
                5: Fraction(14, 144),
                6: Fraction(1, 24),
                7: Fraction(1, 144),
            },
        ),
    ],
)
def test_rank_two_advantage_disadvantage_distribution_matches_known_profile(
    advantage_disadvantage: int,
    expected_pmf: dict[int, Fraction],
) -> None:
    distribution = distribution_for_rank_with_advantage(
        SkillRank.TWO,
        advantage_disadvantage=advantage_disadvantage,
    )

    assert distribution.pmf == expected_pmf


@pytest.mark.parametrize("advantage_disadvantage", [-2, -1, 0, 1, 2])
def test_advantage_disadvantage_distribution_probability_mass_sums_to_one(
    advantage_disadvantage: int,
) -> None:
    distribution = distribution_for_rank_with_advantage(
        SkillRank.THREE,
        advantage_disadvantage=advantage_disadvantage,
    )

    assert sum(distribution.pmf.values(), start=Fraction()) == Fraction(1, 1)


def test_static_check_applies_positive_circumstance() -> None:
    summary = static_check(SkillRank.TWO, 4, circumstance=1)

    assert summary.circumstance == 1
    assert summary.probability_gt == Fraction(15, 24)
    assert summary.probability_eq == Fraction(5, 24)
    assert summary.probability_gte == Fraction(20, 24)
    assert summary.probability_lte == Fraction(9, 24)


def test_static_check_applies_negative_circumstance() -> None:
    summary = static_check(SkillRank.TWO, 4, circumstance=-2)

    assert summary.circumstance == -2
    assert summary.probability_gt == Fraction(1, 24)
    assert summary.probability_eq == Fraction(4, 24)
    assert summary.probability_gte == Fraction(5, 24)
    assert summary.probability_lte == Fraction(23, 24)


def test_static_check_applies_advantage() -> None:
    summary = static_check(SkillRank.ONE, 2, advantage_disadvantage=1)

    assert summary.advantage_disadvantage == 1
    assert summary.probability_gt == Fraction(3, 4)
    assert summary.probability_eq == Fraction(3, 16)
    assert summary.probability_gte == Fraction(15, 16)
    assert summary.probability_lte == Fraction(1, 4)


def test_static_check_applies_disadvantage() -> None:
    summary = static_check(SkillRank.ONE, 2, advantage_disadvantage=-1)

    assert summary.advantage_disadvantage == -1
    assert summary.probability_gt == Fraction(1, 4)
    assert summary.probability_eq == Fraction(5, 16)
    assert summary.probability_gte == Fraction(9, 16)
    assert summary.probability_lte == Fraction(3, 4)


def test_static_check_applies_circumstance_after_advantage() -> None:
    summary = static_check(SkillRank.ONE, 2, circumstance=1, advantage_disadvantage=1)

    assert summary.circumstance == 1
    assert summary.advantage_disadvantage == 1
    assert summary.probability_gt == Fraction(15, 16)
    assert summary.probability_eq == Fraction(1, 16)
    assert summary.probability_lte == Fraction(1, 16)


@pytest.mark.parametrize("rank", ALL_SKILL_RANKS)
@pytest.mark.parametrize("circumstance", [-3, 0, 3])
def test_static_check_internal_relationships(rank: SkillRank, circumstance: int) -> None:
    for dc in range(0, 26):
        summary = static_check(rank, dc, circumstance=circumstance)
        distribution = distribution_for_rank(rank).shifted(circumstance)
        expected_lte = sum(
            (
                probability
                for result, probability in distribution.ordered_pmf
                if result <= dc
            ),
            start=Fraction(),
        )
        assert summary.circumstance == circumstance
        assert summary.probability_gt + summary.probability_eq == summary.probability_gte
        assert summary.probability_lte == expected_lte
        assert summary.probability_gt + summary.probability_lte == Fraction(1, 1)
        assert Fraction() <= summary.probability_gt <= Fraction(1, 1)
        assert Fraction() <= summary.probability_eq <= Fraction(1, 1)
        assert Fraction() <= summary.probability_lte <= Fraction(1, 1)


@given(rank=RANK_STRATEGY, dc=st.integers(min_value=0, max_value=24))
def test_static_check_probability_is_monotonic(rank: SkillRank, dc: int) -> None:
    current = static_check(rank, dc)
    next_summary = static_check(rank, dc + 1)
    assert current.probability_gt >= next_summary.probability_gt
    assert current.probability_lte <= next_summary.probability_lte


@given(
    rank=RANK_STRATEGY,
    dc=st.integers(min_value=0, max_value=24),
    circumstance=st.integers(min_value=-40, max_value=39),
)
def test_static_check_probability_is_monotonic_by_circumstance(
    rank: SkillRank,
    dc: int,
    circumstance: int,
) -> None:
    current = static_check(rank, dc, circumstance=circumstance)
    increased = static_check(rank, dc, circumstance=circumstance + 1)
    assert current.probability_gt <= increased.probability_gt
    assert current.probability_lte >= increased.probability_lte


@pytest.mark.parametrize("dc", range(0, 8))
def test_static_check_probability_is_monotonic_by_advantage_disadvantage(dc: int) -> None:
    disadvantage = static_check(SkillRank.TWO, dc, advantage_disadvantage=-1)
    normal = static_check(SkillRank.TWO, dc)
    advantage = static_check(SkillRank.TWO, dc, advantage_disadvantage=1)

    assert disadvantage.probability_gt <= normal.probability_gt <= advantage.probability_gt
    assert disadvantage.probability_lte >= normal.probability_lte >= advantage.probability_lte


@given(attacker=RANK_STRATEGY, defender=RANK_STRATEGY)
def test_opposed_symmetry_relationship(attacker: SkillRank, defender: SkillRank) -> None:
    forward = opposed_roll(attacker, defender)
    reverse = opposed_roll(defender, attacker)
    assert forward.probability_tie == reverse.probability_tie
    assert forward.probability_attacker_lte == (
        Fraction(1, 1) - forward.probability_attacker_win
    )
    assert (
        forward.probability_attacker_win
        + reverse.probability_attacker_win
        + forward.probability_tie
        == Fraction(1, 1)
    )


@pytest.mark.parametrize(
    (
        "attacker_circumstance",
        "defender_circumstance",
        "expected_win",
        "expected_tie",
        "expected_margin",
    ),
    [
        (1, 0, Fraction(85, 144), Fraction(23, 144), Fraction(277, 192)),
        (0, 1, Fraction(1, 4), Fraction(23, 144), Fraction(85, 192)),
        (2, -1, Fraction(503, 576), Fraction(11, 144), Fraction(883, 288)),
    ],
)
def test_opposed_roll_applies_circumstances(
    attacker_circumstance: int,
    defender_circumstance: int,
    expected_win: Fraction,
    expected_tie: Fraction,
    expected_margin: Fraction,
) -> None:
    summary = opposed_roll(
        SkillRank.TWO,
        SkillRank.TWO,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
    )

    assert summary.attacker_circumstance == attacker_circumstance
    assert summary.defender_circumstance == defender_circumstance
    assert summary.probability_attacker_win == expected_win
    assert summary.probability_tie == expected_tie
    assert summary.probability_attacker_lte == Fraction(1, 1) - expected_win
    assert summary.expected_positive_margin == expected_margin


@pytest.mark.parametrize(
    (
        "attacker_advantage_disadvantage",
        "defender_advantage_disadvantage",
        "expected_win",
        "expected_tie",
        "expected_lte",
        "expected_margin",
    ),
    [
        (1, 0, Fraction(319, 576), Fraction(17, 96), Fraction(257, 576), Fraction(1435, 1152)),
        (0, 1, Fraction(155, 576), Fraction(17, 96), Fraction(421, 576), Fraction(563, 1152)),
        (
            1,
            -1,
            Fraction(1847, 2592),
            Fraction(187, 1296),
            Fraction(745, 2592),
            Fraction(36025, 20736),
        ),
    ],
)
def test_opposed_roll_applies_advantage_disadvantage(
    attacker_advantage_disadvantage: int,
    defender_advantage_disadvantage: int,
    expected_win: Fraction,
    expected_tie: Fraction,
    expected_lte: Fraction,
    expected_margin: Fraction,
) -> None:
    summary = opposed_roll(
        SkillRank.TWO,
        SkillRank.TWO,
        attacker_advantage_disadvantage=attacker_advantage_disadvantage,
        defender_advantage_disadvantage=defender_advantage_disadvantage,
    )

    assert summary.attacker_advantage_disadvantage == attacker_advantage_disadvantage
    assert summary.defender_advantage_disadvantage == defender_advantage_disadvantage
    assert summary.probability_attacker_win == expected_win
    assert summary.probability_tie == expected_tie
    assert summary.probability_attacker_lte == expected_lte
    assert summary.probability_attacker_lte == Fraction(1, 1) - expected_win
    assert summary.expected_positive_margin == expected_margin


@given(
    attacker=RANK_STRATEGY,
    defender=RANK_STRATEGY,
    attacker_circumstance=st.integers(min_value=-5, max_value=5),
    defender_circumstance=st.integers(min_value=-5, max_value=5),
)
def test_opposed_symmetry_relationship_with_circumstances(
    attacker: SkillRank,
    defender: SkillRank,
    attacker_circumstance: int,
    defender_circumstance: int,
) -> None:
    forward = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
    )
    reverse = opposed_roll(
        defender,
        attacker,
        attacker_circumstance=defender_circumstance,
        defender_circumstance=attacker_circumstance,
    )

    assert forward.probability_tie == reverse.probability_tie
    assert forward.probability_attacker_lte == (
        Fraction(1, 1) - forward.probability_attacker_win
    )
    assert (
        forward.probability_attacker_win
        + reverse.probability_attacker_win
        + forward.probability_tie
        == Fraction(1, 1)
    )


@settings(deadline=None)
@given(
    attacker=RANK_STRATEGY,
    defender=RANK_STRATEGY,
    attacker_circumstance=st.integers(min_value=-3, max_value=3),
    defender_circumstance=st.integers(min_value=-3, max_value=3),
    attacker_advantage_disadvantage=st.integers(min_value=-1, max_value=1),
    defender_advantage_disadvantage=st.integers(min_value=-1, max_value=1),
)
def test_opposed_symmetry_relationship_with_modifiers(
    attacker: SkillRank,
    defender: SkillRank,
    attacker_circumstance: int,
    defender_circumstance: int,
    attacker_advantage_disadvantage: int,
    defender_advantage_disadvantage: int,
) -> None:
    forward = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
        attacker_advantage_disadvantage=attacker_advantage_disadvantage,
        defender_advantage_disadvantage=defender_advantage_disadvantage,
    )
    reverse = opposed_roll(
        defender,
        attacker,
        attacker_circumstance=defender_circumstance,
        defender_circumstance=attacker_circumstance,
        attacker_advantage_disadvantage=defender_advantage_disadvantage,
        defender_advantage_disadvantage=attacker_advantage_disadvantage,
    )

    assert forward.probability_tie == reverse.probability_tie
    assert forward.probability_attacker_lte == (
        Fraction(1, 1) - forward.probability_attacker_win
    )
    assert (
        forward.probability_attacker_win
        + reverse.probability_attacker_win
        + forward.probability_tie
        == Fraction(1, 1)
    )


@given(
    attacker=RANK_STRATEGY,
    defender=RANK_STRATEGY,
    attacker_circumstance=st.integers(min_value=-5, max_value=4),
    defender_circumstance=st.integers(min_value=-5, max_value=5),
)
def test_opposed_roll_improves_with_attacker_circumstance(
    attacker: SkillRank,
    defender: SkillRank,
    attacker_circumstance: int,
    defender_circumstance: int,
) -> None:
    current = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
    )
    increased = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance + 1,
        defender_circumstance=defender_circumstance,
    )

    assert current.probability_attacker_win <= increased.probability_attacker_win
    assert current.expected_positive_margin <= increased.expected_positive_margin


@settings(deadline=None)
@given(
    attacker=RANK_STRATEGY,
    defender=RANK_STRATEGY,
    attacker_circumstance=st.integers(min_value=-3, max_value=3),
    defender_circumstance=st.integers(min_value=-3, max_value=3),
    attacker_advantage_disadvantage=st.integers(min_value=-1, max_value=0),
    defender_advantage_disadvantage=st.integers(min_value=-1, max_value=1),
)
def test_opposed_roll_improves_with_attacker_advantage_disadvantage(
    attacker: SkillRank,
    defender: SkillRank,
    attacker_circumstance: int,
    defender_circumstance: int,
    attacker_advantage_disadvantage: int,
    defender_advantage_disadvantage: int,
) -> None:
    current = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
        attacker_advantage_disadvantage=attacker_advantage_disadvantage,
        defender_advantage_disadvantage=defender_advantage_disadvantage,
    )
    increased = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
        attacker_advantage_disadvantage=attacker_advantage_disadvantage + 1,
        defender_advantage_disadvantage=defender_advantage_disadvantage,
    )

    assert current.probability_attacker_win <= increased.probability_attacker_win
    assert current.expected_positive_margin <= increased.expected_positive_margin


@given(
    attacker=RANK_STRATEGY,
    defender=RANK_STRATEGY,
    attacker_circumstance=st.integers(min_value=-5, max_value=5),
    defender_circumstance=st.integers(min_value=-5, max_value=4),
)
def test_opposed_roll_declines_with_defender_circumstance(
    attacker: SkillRank,
    defender: SkillRank,
    attacker_circumstance: int,
    defender_circumstance: int,
) -> None:
    current = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
    )
    increased = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance + 1,
    )

    assert current.probability_attacker_win >= increased.probability_attacker_win
    assert current.expected_positive_margin >= increased.expected_positive_margin


@settings(deadline=None)
@given(
    attacker=RANK_STRATEGY,
    defender=RANK_STRATEGY,
    attacker_circumstance=st.integers(min_value=-3, max_value=3),
    defender_circumstance=st.integers(min_value=-3, max_value=3),
    attacker_advantage_disadvantage=st.integers(min_value=-1, max_value=1),
    defender_advantage_disadvantage=st.integers(min_value=-1, max_value=0),
)
def test_opposed_roll_declines_with_defender_advantage_disadvantage(
    attacker: SkillRank,
    defender: SkillRank,
    attacker_circumstance: int,
    defender_circumstance: int,
    attacker_advantage_disadvantage: int,
    defender_advantage_disadvantage: int,
) -> None:
    current = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
        attacker_advantage_disadvantage=attacker_advantage_disadvantage,
        defender_advantage_disadvantage=defender_advantage_disadvantage,
    )
    increased = opposed_roll(
        attacker,
        defender,
        attacker_circumstance=attacker_circumstance,
        defender_circumstance=defender_circumstance,
        attacker_advantage_disadvantage=attacker_advantage_disadvantage,
        defender_advantage_disadvantage=defender_advantage_disadvantage + 1,
    )

    assert current.probability_attacker_win >= increased.probability_attacker_win
    assert current.expected_positive_margin >= increased.expected_positive_margin


def test_opposed_metric_matrices_apply_circumstances() -> None:
    _pools, win_matrix, margin_matrix = opposed_metric_matrices(
        attacker_circumstance=1,
        defender_circumstance=0,
    )
    summary = opposed_roll(
        SkillRank.TWO,
        SkillRank.TWO,
        attacker_circumstance=1,
        defender_circumstance=0,
    )

    assert win_matrix[1, 1] == pytest.approx(float(summary.probability_attacker_win))
    assert margin_matrix[1, 1] == pytest.approx(float(summary.expected_positive_margin))


def test_opposed_metric_matrices_apply_advantage_disadvantage_and_circumstances() -> None:
    _pools, win_matrix, margin_matrix = opposed_metric_matrices(
        attacker_circumstance=1,
        defender_circumstance=-1,
        attacker_advantage_disadvantage=1,
        defender_advantage_disadvantage=-1,
    )
    summary = opposed_roll(
        SkillRank.TWO,
        SkillRank.TWO,
        attacker_circumstance=1,
        defender_circumstance=-1,
        attacker_advantage_disadvantage=1,
        defender_advantage_disadvantage=-1,
    )

    assert win_matrix[1, 1] == pytest.approx(float(summary.probability_attacker_win))
    assert margin_matrix[1, 1] == pytest.approx(float(summary.expected_positive_margin))


@pytest.mark.parametrize("rank", ALL_SKILL_RANKS)
def test_defender_wins_ties_for_equal_ranks(rank: SkillRank) -> None:
    summary = opposed_roll(rank, rank)
    assert summary.probability_tie > Fraction()
    assert summary.probability_attacker_win == (Fraction(1, 1) - summary.probability_tie) / 2
    assert summary.probability_attacker_lte == (
        Fraction(1, 1) - summary.probability_attacker_win
    )


def test_minor_injury_upgrades_when_minor_track_is_full() -> None:
    combatant = Combatant(
        name="Guardian",
        combat=CombatProfile(
            attack_skill_rank=SkillRank.THREE,
            defense_skill_rank=SkillRank.THREE,
            initiative_skill_rank=SkillRank.THREE,
        ),
        injury_track=InjuryTrack(minor_capacity=0, major_capacity=2),
    )
    state = CombatState(combatant=combatant)
    updated_state, severity = apply_injury(state, remaining_damage=2)
    assert severity is InjurySeverity.MAJOR
    assert updated_state.major_injuries == 1
    assert updated_state.minor_injuries == 0


def test_major_injury_overflow_causes_unconsciousness() -> None:
    defender = Combatant(
        name="Target",
        combat=CombatProfile(
            attack_skill_rank=SkillRank.ONE,
            defense_skill_rank=SkillRank.ONE,
            initiative_skill_rank=SkillRank.ONE,
        ),
        armor=Armor(rating=1),
        injury_track=InjuryTrack(minor_capacity=1, major_capacity=1),
    )
    initial_state = CombatState(combatant=defender, major_injuries=1)
    outcome = resolve_martial_attack(
        attacker_result=9,
        defender_result=4,
        defender_state=initial_state,
    )
    assert outcome.hit is True
    assert outcome.damage_after_armor == 4
    assert outcome.injury_severity is InjurySeverity.MAJOR
    assert outcome.target_state.unconscious is True
    assert outcome.target_state.bleeding_out is True


@pytest.mark.parametrize("attacker", ALL_SKILL_RANKS)
@pytest.mark.parametrize("defender", ALL_SKILL_RANKS)
def test_opposed_metrics_match_exact_counts(attacker: SkillRank, defender: SkillRank) -> None:
    attacks = RANK_OUTCOME_COUNTS[attacker]
    defenses = RANK_OUTCOME_COUNTS[defender]
    total = sum(attacks) * sum(defenses)
    # Each index is one below the score. A positive index difference is the winning margin.
    wins = sum(count * sum(defenses[:index]) for index, count in enumerate(attacks))
    margin = sum(
        (attack - defense) * attack_count * defense_count
        for attack, attack_count in enumerate(attacks)
        for defense, defense_count in enumerate(defenses[:attack])
    )
    summary = opposed_roll(attacker, defender)
    assert summary.probability_attacker_win == Fraction(wins, total)
    assert summary.expected_positive_margin == Fraction(margin, total)


@pytest.mark.parametrize("defender", ALL_SKILL_RANKS)
def test_d4_attacks_match_spreadsheet(defender: SkillRank) -> None:
    # A d4 cannot beat any defender score changed by the tied-maximum rule (4 or higher).
    summary = opposed_roll(SkillRank.ONE, defender)
    assert float(summary.probability_attacker_win) == pytest.approx(
        REFERENCE_DATA["opposed_win"]["d4"][defender.label], abs=1e-9
    )
    assert float(summary.expected_positive_margin) == pytest.approx(
        REFERENCE_DATA["opposed_expected_margin"]["d4"][defender.label], abs=1e-9
    )


@pytest.mark.parametrize("rank", ALL_SKILL_RANKS)
def test_static_metrics_match_exact_counts(rank: SkillRank) -> None:
    counts = RANK_OUTCOME_COUNTS[rank]
    total = sum(counts)
    for dc in range(26):
        summary = static_check(rank, dc)
        equal = counts[dc - 1] if 1 <= dc <= len(counts) else 0
        assert summary.probability_eq == Fraction(equal, total)
        assert summary.probability_gt == Fraction(sum(counts[dc:]), total)
        assert summary.probability_lte == Fraction(sum(counts[:dc]), total)


# DCs whose exact probabilities differ when enumerating all rolls under both rules.
# At rank 5 as many rolls move into score 10 as leave it, so equality at DC 10 still matches.
@pytest.mark.parametrize(
    ("rank", "changed_gt", "changed_eq"),
    [
        (SkillRank.ONE, set(), set()),
        (SkillRank.TWO, {4}, {4, 5}),
        (SkillRank.THREE, {4, 6, 7}, set(range(4, 9))),
        (SkillRank.FOUR, {4, *range(6, 11)}, set(range(4, 12))),
        (SkillRank.FIVE, {4, *range(6, 14)}, {*range(4, 10), *range(11, 15)}),
        (SkillRank.SIX, {4, *range(6, 17)}, set(range(4, 18))),
    ],
)
def test_static_checks_match_spreadsheet_for_unaffected_scores(
    rank: SkillRank, changed_gt: set[int], changed_eq: set[int]
) -> None:
    for table, metric, changed in (
        ("static_gt", "probability_gt", changed_gt),
        ("static_eq", "probability_eq", changed_eq),
    ):
        for key, expected in REFERENCE_DATA[table][rank.label].items():
            dc = int(key)
            if dc in changed:
                continue
            actual = getattr(static_check(rank, dc), metric)
            assert float(actual) == pytest.approx(expected, abs=1e-10), (rank, table, dc)
