import { beforeEach, describe, expect, it } from 'vitest';
import { useGameStore } from './gameStore';

const initialState = useGameStore.getState();

const statePayload = (overrides = {}) => ({
  home_team: { id: 'BAL', short_name: 'BAL' },
  away_team: { id: 'CIN', short_name: 'CIN' },
  home_score: 0,
  away_score: 0,
  quarter: 1,
  time_remaining: 700,
  possession: 'home',
  ball_position: 40,
  field_position: 'BAL 40',
  down: 1,
  yards_to_go: 10,
  game_over: false,
  home_timeouts: 3,
  away_timeouts: 3,
  human_is_home: true,
  human_team_id: 'BAL',
  cpu_team_id: 'CIN',
  player_offense: true,
  is_kickoff: false,
  pending_pat: false,
  halftime_pending: false,
  is_overtime: false,
  ...overrides,
});

describe('gameStore coach assist state', () => {
  beforeEach(() => {
    useGameStore.setState(initialState, true);
  });

  it('maps backend coach fields into store state', () => {
    useGameStore.getState().updateGameState(statePayload({
      coach_available: true,
      coach_assist: 'full',
      coach_briefing: { briefing_id: 2, side: 'offense' },
      default_play: '6',
      default_label: 'Short Pass',
      default_source: 'coach',
      clock_tip: 'Two-minute warning',
    }));

    expect(useGameStore.getState()).toMatchObject({
      coachAvailable: true,
      coachAssist: 'full',
      coachBriefing: { briefing_id: 2, side: 'offense' },
      defaultPlay: '6',
      defaultLabel: 'Short Pass',
      defaultSource: 'coach',
      clockTip: 'Two-minute warning',
    });
  });

  it('defaults safely when a legacy response omits coach fields', () => {
    useGameStore.setState({
      coachAvailable: true,
      coachAssist: 'full',
      coachBriefing: { briefing_id: 9 },
      defaultPlay: '6',
      defaultSource: 'coach',
      clockTip: 'old',
    });
    useGameStore.getState().updateGameState(statePayload());

    expect(useGameStore.getState()).toMatchObject({
      coachAvailable: false,
      coachAssist: 'off',
      coachBriefing: null,
      defaultPlay: null,
      defaultLabel: null,
      defaultSource: 'classic',
      clockTip: '',
    });
  });

  it('clears coach state on reset', () => {
    useGameStore.setState({
      coachAvailable: true,
      coachAssist: 'hints',
      coachBriefing: { briefing_id: 1 },
      defaultPlay: '6',
      clockTip: 'tip',
    });
    useGameStore.getState().reset();
    expect(useGameStore.getState()).toMatchObject({
      coachAvailable: false,
      coachAssist: 'off',
      coachBriefing: null,
      defaultPlay: null,
      defaultSource: 'classic',
      clockTip: '',
    });
  });
});


  it('maps field-goal advice and clears it for legacy or reset state', () => {
    const advice = {
      offered: true,
      statistical_distance: 54,
      distance_to_goal: 37,
      make_percent: 6,
      make_percent_label: '6%',
      recommended_play: 'P',
      show_percentage: false,
      warning: 'Long shot: only 6% chart make. Try anyway? (y/N)',
      warning_message: 'Long shot: only 6% chart make.',
      warning_kind: 'long_shot',
    };
    useGameStore.getState().updateGameState(statePayload({ field_goal_advice: advice }));
    expect(useGameStore.getState().fieldGoalAdvice).toEqual(advice);

    useGameStore.getState().updateGameState(statePayload());
    expect(useGameStore.getState().fieldGoalAdvice).toBeNull();

    useGameStore.setState({ fieldGoalAdvice: advice });
    useGameStore.getState().reset();
    expect(useGameStore.getState().fieldGoalAdvice).toBeNull();
  });
