import { gameFetch } from '../runtime/gameFetch';
import { create } from 'zustand'

const initialGameState = {
  homeTeam: null,
  awayTeam: null,
  homeScore: 0,
  awayScore: 0,
  homeStats: null,
  awayStats: null,
  quarter: 1,
  timeRemaining: 900,
  possession: 'home',
  ballPosition: 35,
  down: 1,
  yardsToGo: 10,
  homeTimeouts: 3,
  awayTimeouts: 3,
  humanPlaysOffense: true,
  humanIsHome: null,
  humanTeamId: null,
  humanPlaySelected: null,
  cpuPlaySelected: null,
  gameOver: false,
  playResult: null,
  cpuFourthDownDecision: null,
  showCpuDecision: false,
  pendingDefensePlay: null,
  pendingCpuFourthDown: null,
  pendingExtraPoint: null,
  canGoForTwo: false,
  pendingPat: false,
  pendingTryQuarter: null,
  pendingPenalty: null,
  restoredPendingResult: null,
  difficulty: 'medium',
  coachAvailable: false,
  coachAssist: 'off',
  coachPanelHidden: false,
  coachBriefing: null,
  defaultPlay: null,
  defaultLabel: null,
  defaultSource: 'classic',
  clockTip: '',
  fieldGoalAdvice: null,
  playLogVersion: 0,
  isKickoff: false,
  kickoffOnsideEligible: false,
  kickoffOnsideReason: null,
  halftimePending: false,
  untimedDownPending: false,
  twoMinuteWarningCalled: false,
  twoMinuteWarningHalf: null,
  playLog: [],
  authoritativeHistory: false,
  currentSeason: '1983',
  rulesSeason: null,
  fieldPosition: '',
  isOvertime: false,
  otPeriod: 0,
  overtimePending: false,
  otCoinTossPending: false,
  otCoinTossWinner: null,
  otDecisionType: null,
  otChoiceTeam: null,
  otRules: null,
  noHuddleMode: false,
  selectedModifier: null, // 'T', '+', 'S', or null
}

export const useGameStore = create((set, get) => ({
  gamePhase: 'menu',
  gameId: null,
  ...initialGameState,

  setGamePhase: (phase) => set({ gamePhase: phase }),
  setGameId: (id) => set({ gameId: id }),
  restoreSession: (response, metadata = {}) => {
    set({ ...initialGameState, gameId: response.game_id });
    get().updateGameState(response.game_state, { suppressTwoMinuteWarning: true });
    const state = response.game_state;
    const pending = response.pending_result || null;
    const hasPendingChoice = pending?.pending_penalty_decision || pending?.pending_end_zone_interception_return_decision;
    set({ restoredPendingResult: pending,
      gamePhase: hasPendingChoice || state.pending_pat ? 'playing' : state.game_over ? 'gameOver' : (response.game_phase || metadata.phase) === 'coinToss' ? 'coinToss' : 'playing',
      playLog: response.play_history || state.play_history || [],
      noHuddleMode: metadata.noHuddleMode === true,
      selectedModifier: metadata.selectedModifier || null,
      difficulty: response.difficulty || state.difficulty || 'medium',
    });
  },
  setIsKickoff: (value) => set({ isKickoff: value }),
  setPendingPat: (value) => set({ pendingPat: value }),
  setCurrentSeason: (season) => set({ currentSeason: season }),
  setPossession: (possession) => set({ possession: possession }),
  setPlayerOffense: (offense) => set({ playerOffense: offense }),
  setPlayLog: (log) => set({ playLog: log }),
  addToPlayLog: (entry) => set((state) => state.authoritativeHistory ? {} : ({ playLog: [...state.playLog, entry] })),
  
  setHumanPlay: (play) => set({ humanPlaySelected: play }),
  setCpuPlay: (play) => set({ cpuPlaySelected: play }),
  setPlayResult: (result) => set({ playResult: result }),
  setCpuFourthDownDecision: (decision) => set({ cpuFourthDownDecision: decision, showCpuDecision: true }),
  clearCpuFourthDownDecision: () => set({ cpuFourthDownDecision: null, showCpuDecision: false }),
  setShowCpuDecision: (show) => set({ showCpuDecision: show }),
  setPendingDefensePlay: (play) => set({ pendingDefensePlay: play }),
  clearPendingDefensePlay: () => set({ pendingDefensePlay: null }),
  setPendingCpuFourthDown: (decision) => set({ pendingCpuFourthDown: decision }),
  clearPendingCpuFourthDown: () => set({ pendingCpuFourthDown: null }),
  setPendingExtraPoint: (data) => set({ pendingExtraPoint: data, canGoForTwo: data?.canGoForTwo || false }),
  clearPendingExtraPoint: () => set({ pendingExtraPoint: null, canGoForTwo: false }),
  setPendingPenalty: (data) => set({ pendingPenalty: data }),
  clearPendingPenalty: () => set({ pendingPenalty: null }),
  
  // Play modifier actions
  toggleNoHuddleMode: () => set((state) => ({ noHuddleMode: !state.noHuddleMode })),
  setNoHuddleMode: (value) => set({ noHuddleMode: value }),
  setModifier: (modifier) => set({ selectedModifier: modifier }),
  clearModifiers: () => set({ selectedModifier: null }),
  
  updateGameState: (state, options = {}) => {
    // A response that carries engine history owns the log for this update only.
    // The browser's action handlers still append their display entry after the
    // response, so a later response without history must not suppress it.
    const authoritativeHistory = Array.isArray(state.play_history)
    if (authoritativeHistory) set({playLog:state.play_history});
    const possession = state.possession
    // Backend sends player_offense, not human_plays_offense
    const playerIsOnOffense = state.player_offense !== undefined ? state.player_offense : true
    
    // human_is_home comes from backend
    const human_is_home = state.human_is_home !== undefined ? state.human_is_home : state.humanIsHome
    
    // is_kickoff comes from backend after a score
    const isKickoff = state.is_kickoff || false
    const kickoffOnsideEligible = state.kickoff_onside_eligible === true
    const kickoffOnsideReason = state.kickoff_onside_reason || null
    
    // pending_pat comes from backend after a touchdown
    const pendingPat = state.pending_pat || false
    const pendingTryQuarter = pendingPat ? (state.pending_try_quarter ?? null) : null
    
    // overtime state
    const isOvertime = state.is_overtime || false
    const otPeriod = state.ot_period || 0
    const overtimePending = state.overtime_pending || false
    const otCoinTossPending = state.ot_coin_toss_pending || false
    const otCoinTossWinner = state.ot_coin_toss_winner || null
    const otDecisionType = state.ot_decision_type || null
    const otChoiceTeam = state.ot_choice_team || null
    const otRules = state.ot_rules || null
    
    // human_team_id comes from backend
    const human_team_id = state.human_team_id || state.humanTeamId

    // Coach Assist is engine-owned; legacy responses without these fields stay classic.
    const coachAvailable = state.coach_available === true
    const coachAssist = typeof state.coach_assist === 'string' ? state.coach_assist : 'off'
    const coachBriefing = state.coach_briefing || null
    const defaultPlay = state.default_play ?? null
    const defaultLabel = state.default_label ?? null
    const defaultSource = state.default_source || 'classic'
    const clockTip = state.clock_tip || ''
    const fieldGoalAdvice = state.field_goal_advice || null
    
    // Check if possession changed to reset no-huddle mode
    const currentPossession = get().possession
    const possessionChanged = currentPossession && currentPossession !== possession
    const homeStats = state.home_stats !== undefined ? state.home_stats : get().homeStats
    const awayStats = state.away_stats !== undefined ? state.away_stats : get().awayStats
    // Engine-owned two-minute warning is sticky for the half. Surface only the
    // false-to-true edge, and clear the notice on the next state update.
    const previousWarningCalled = get().twoMinuteWarningCalled === true
    const warningCalled = state.two_minute_warning_called === true
    const warningQuarter = state.quarter ?? get().quarter
    const twoMinuteWarningHalf = (
      warningCalled && !previousWarningCalled && !options.suppressTwoMinuteWarning
    ) ? (warningQuarter === 2 ? 'first' : warningQuarter === 4 ? 'second' : null) : null
    
    set({
      homeTeam: state.home_team,
      awayTeam: state.away_team,
      homeScore: state.home_score,
      awayScore: state.away_score,
      homeStats,
      awayStats,
      quarter: state.quarter,
      timeRemaining: state.time_remaining,
      possession: possession,
      ballPosition: state.ball_position,
      fieldPosition: state.field_position || '',
      down: state.down,
      yardsToGo: state.yards_to_go,
      gameOver: state.game_over,
      homeTimeouts: state.home_timeouts,
      awayTimeouts: state.away_timeouts,
      humanIsHome: human_is_home,
      humanTeamId: human_team_id,
      playerOffense: playerIsOnOffense,
      isKickoff: isKickoff,
      kickoffOnsideEligible,
      kickoffOnsideReason,
      // Engine-owned halftime signal (first half over, second-half kickoff owed).
      halftimePending: state.halftime_pending || false,
      // Engine-owned untimed-down signal for an accepted foul at 0:00.
      untimedDownPending: state.untimed_down_pending === true,
      twoMinuteWarningCalled: warningCalled,
      twoMinuteWarningHalf,
      pendingPat: pendingPat,
      pendingTryQuarter,
      canGoForTwo: state.can_go_for_two === true,
      isOvertime: isOvertime,
      otPeriod: otPeriod,
      overtimePending,
      otCoinTossPending,
      otCoinTossWinner,
      otDecisionType,
      otChoiceTeam,
      otRules,
      authoritativeHistory,
      // Reset no-huddle mode on possession change
      noHuddleMode: possessionChanged ? false : get().noHuddleMode,
      // Update season from backend if provided
      currentSeason: state.season || get().currentSeason,
      rulesSeason: state.rules_season || state.season || get().rulesSeason,
      coachAvailable,
      coachAssist,
      coachPanelHidden: state.coach_panel_hidden === true,
      coachBriefing,
      defaultPlay,
      defaultLabel,
      defaultSource,
      clockTip,
      fieldGoalAdvice,
    })
  },
   
  startNewGame: (gameData) => {
    const possession = gameData.possession
    const humanPlaysOffense = gameData.human_plays_offense
    const human_is_home = gameData.home_team?.id === gameData.human_team_id
    
    // humanIsOnOffense depends on possession relative to where the human plays
    // At game start, possession is 'away' (away team receives kickoff)
    let humanControlsOffense = false
    if (human_is_home !== undefined) {
      const possession_at_human_end = (possession === 'home' && human_is_home) || (possession === 'away' && !human_is_home)
      humanControlsOffense = possession_at_human_end ? humanPlaysOffense : !humanPlaysOffense
    }
    
    set({
      gameId: gameData.game_id,
      canGoForTwo: gameData.can_go_for_two === true,
      homeTeam: gameData.home_team,
      awayTeam: gameData.away_team,
      homeScore: gameData.home_score,
      awayScore: gameData.away_score,
      homeStats: gameData.home_stats ?? null,
      awayStats: gameData.away_stats ?? null,
      quarter: gameData.quarter,
      timeRemaining: gameData.time_remaining,
      possession: possession,
      ballPosition: gameData.ball_position,
      fieldPosition: gameData.field_position || '',
      down: gameData.down,
      yardsToGo: gameData.yards_to_go,
      homeTimeouts: 3,
      awayTimeouts: 3,
      twoMinuteWarningCalled: gameData.two_minute_warning_called === true,
      twoMinuteWarningHalf: null,
      humanPlaysOffense: humanPlaysOffense,
      humanIsOnOffense: humanControlsOffense,
      humanIsHome: human_is_home,
      playerOffense: humanControlsOffense,
      humanTeamId: gameData.human_team_id,
      cpuTeamId: gameData.cpu_team_id,
      humanPlaySelected: null,
      cpuPlaySelected: null,
      playResult: null,
      gameOver: false,
      cpuFourthDownDecision: null,
      currentSeason: gameData.season || gameData.currentSeason || '1983',
      fieldGoalAdvice: null,
    })
  },

  resetGameState: () => set(initialGameState),
  
  reset: () => set({ gamePhase: 'menu', gameId: null, playLog: [], ...initialGameState }),
  
  saveGame: (gameData) => {
    const saveData = {
      gameId: gameData.gameId,
      homeTeam: gameData.homeTeam,
      awayTeam: gameData.awayTeam,
      homeScore: gameData.homeScore,
      awayScore: gameData.awayScore,
      homeStats: gameData.homeStats,
      awayStats: gameData.awayStats,
      quarter: gameData.quarter,
      timeRemaining: gameData.timeRemaining,
      possession: gameData.possession,
      ballPosition: gameData.ballPosition,
      down: gameData.down,
      yardsToGo: gameData.yardsToGo,
      homeTimeouts: gameData.homeTimeouts,
      awayTimeouts: gameData.awayTimeouts,
      humanPlaysOffense: gameData.humanPlaysOffense,
      humanTeamId: gameData.humanTeamId,
      cpuTeamId: gameData.cpuTeamId,
      playLog: gameData.playLog,
      pendingPat: gameData.pendingPat || false,
      pendingTryQuarter: gameData.pendingTryQuarter ?? null,
      savedAt: new Date().toISOString(),
      currentSeason: gameData.currentSeason || get().currentSeason || '1983',
    };
    
    try {
      localStorage.setItem('paydirt_save', JSON.stringify(saveData));
      return true;
    } catch (err) {
      console.error('Failed to save game:', err);
      return false;
    }
  },
  
  loadGame: () => {
    try {
      const savedData = localStorage.getItem('paydirt_save');
      if (savedData) {
        const data = JSON.parse(savedData);
        
        // Convert to replay format and use backend to create new game
        const replayData = {
          game_state: {
            game_id: data.gameId,
            home_team: data.homeTeam,
            away_team: data.awayTeam,
            home_score: data.homeScore,
            away_score: data.awayScore,
            home_stats: data.homeStats ?? null,
            away_stats: data.awayStats ?? null,
            quarter: data.quarter,
            time_remaining: data.timeRemaining,
            possession: data.possession,
            ball_position: data.ballPosition,
            down: data.down,
            yards_to_go: data.yardsToGo,
            game_over: data.gameOver || false,
            home_timeouts: data.homeTimeouts,
            away_timeouts: data.awayTimeouts,
            player_offense: data.humanPlaysOffense,
            human_team_id: data.humanTeamId,
            cpu_team_id: data.cpuTeamId,
            human_is_home: data.homeTeam?.id === data.humanTeamId,
            pending_pat: data.pendingPat || false,
            pending_try_quarter: data.pendingTryQuarter ?? null,
          },
          play_history: data.playLog || [],
          season: data.currentSeason || '2026',
        };
        
        // Use the same fetch as loadReplay
        const apiBase = import.meta.env.VITE_API_BASE || 'http://localhost:8000';
        
        gameFetch(`${apiBase}/api/game/load-replay`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ replay_data: replayData }),
        })
          .then(res => {
            console.log('load-replay response status:', res.status);
            if (!res.ok) {
              return res.text().then(text => {
                console.error('load-replay error response:', text);
                throw new Error('Failed to load game on backend: ' + text);
              });
            }
            return res.json();
          })
          .then(backendData => {
            set({
              gamePhase: 'playing',
              gameId: backendData.game_id,
              homeTeam: backendData.game_state.home_team,
              awayTeam: backendData.game_state.away_team,
              homeScore: backendData.game_state.home_score,
              awayScore: backendData.game_state.away_score,
              homeStats: backendData.game_state.home_stats ?? null,
              awayStats: backendData.game_state.away_stats ?? null,
              quarter: backendData.game_state.quarter,
              timeRemaining: backendData.game_state.time_remaining,
              possession: backendData.game_state.possession,
              ballPosition: backendData.game_state.ball_position,
              fieldPosition: backendData.game_state.field_position || '',
              down: backendData.game_state.down,
              yardsToGo: backendData.game_state.yards_to_go,
              homeTimeouts: backendData.game_state.home_timeouts,
              awayTimeouts: backendData.game_state.away_timeouts,
              humanPlaysOffense: backendData.game_state.player_offense,
              humanTeamId: backendData.game_state.human_team_id,
              cpuTeamId: backendData.game_state.cpu_team_id,
              humanIsHome: backendData.game_state.human_is_home,
              playerOffense: backendData.game_state.player_offense,
              playLog: replayData.play_history || [],
              isKickoff: backendData.game_state.is_kickoff,
              halftimePending: backendData.game_state.halftime_pending || false,
              untimedDownPending: backendData.game_state.untimed_down_pending === true,
              twoMinuteWarningCalled: backendData.game_state.two_minute_warning_called === true,
              twoMinuteWarningHalf: null,
              pendingPat: backendData.game_state.pending_pat || false,
              pendingTryQuarter: backendData.game_state.pending_try_quarter ?? null,
              canGoForTwo: backendData.game_state.can_go_for_two === true,
              currentSeason: backendData.game_state.season || replayData.season || '1983',
              coachAvailable: backendData.game_state.coach_available === true,
              coachAssist: backendData.game_state.coach_assist || 'off',
              coachPanelHidden: backendData.game_state.coach_panel_hidden === true,
              coachBriefing: backendData.game_state.coach_briefing || null,
              defaultPlay: backendData.game_state.default_play ?? null,
              defaultLabel: backendData.game_state.default_label ?? null,
              defaultSource: backendData.game_state.default_source || 'classic',
              clockTip: backendData.game_state.clock_tip || '',
              fieldGoalAdvice: backendData.game_state.field_goal_advice || null,
            });
          })
          .catch(err => {
            console.error('Failed to load game:', err);
          });
        
        return true;
      }
      return false;
    } catch (err) {
      console.error('Failed to load game:', err);
      return false;
    }
  },
  
  hasSavedGame: () => {
    try {
      return localStorage.getItem('paydirt_save') !== null;
    } catch {
      return false;
    }
  },
  
  hasSavedReplay: () => {
    try {
      return localStorage.getItem('paydirt_replay') !== null;
    } catch {
      return false;
    }
  },
  
  saveReplay: (gameId) => {
    const state = get();
    
    const replayData = {
      replay_id: `replay_${Date.now()}`,
      game_state: {
        game_id: gameId,
        home_team: state.homeTeam,
        away_team: state.awayTeam,
        home_score: state.homeScore,
        away_score: state.awayScore,
        home_stats: state.homeStats,
        away_stats: state.awayStats,
        quarter: state.quarter,
        time_remaining: state.timeRemaining,
        possession: state.possession,
        ball_position: state.ballPosition,
        down: state.down,
        yards_to_go: state.yardsToGo,
        game_over: state.gameOver,
        home_timeouts: state.homeTimeouts,
        away_timeouts: state.awayTimeouts,
        player_offense: state.playerOffense,
        human_team_id: state.humanTeamId,
        cpu_team_id: state.cpuTeamId,
        human_is_home: state.humanIsHome,
        pending_pat: state.pendingPat || false,
        pending_try_quarter: state.pendingTryQuarter ?? null,
        season: state.currentSeason || '2026',
      },
      play_history: state.playLog,
    };
    
    try {
      localStorage.setItem('paydirt_replay', JSON.stringify({
        replay_data: replayData,
        savedAt: new Date().toISOString(),
      }));
      return Promise.resolve(replayData);
    } catch (err) {
      console.error('Failed to save replay:', err);
      return Promise.reject(err);
    }
  },
  
  loadReplay: () => {
    try {
      const savedReplay = localStorage.getItem('paydirt_replay');
      if (savedReplay) {
        const replay = JSON.parse(savedReplay);
        const replayData = replay.replay_data;
        
        if (!replayData || !replayData.game_state) {
          throw new Error('Invalid replay data structure');
        }
        
        const gameState = replayData.game_state;
        const apiBase = import.meta.env.VITE_API_BASE || 'http://localhost:8000';
        
        return gameFetch(`${apiBase}/api/game/load-replay`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ replay_data: replayData }),
        })
          .then(res => {
            if (!res.ok) {
              return res.text().then(text => {
                console.error('Load replay error response:', text);
                throw new Error('Failed to load replay: ' + text);
              });
            }
            return res.json();
          })
          .then(data => {
            set({
              gamePhase: 'playing',
              gameId: data.game_id,
              homeTeam: data.game_state.home_team,
              awayTeam: data.game_state.away_team,
              homeScore: data.game_state.home_score,
              awayScore: data.game_state.away_score,
              homeStats: data.game_state.home_stats ?? null,
              awayStats: data.game_state.away_stats ?? null,
              quarter: data.game_state.quarter,
              timeRemaining: data.game_state.time_remaining,
              possession: data.game_state.possession,
              ballPosition: data.game_state.ball_position,
              fieldPosition: data.game_state.field_position || '',
              down: data.game_state.down,
              yardsToGo: data.game_state.yards_to_go,
              homeTimeouts: data.game_state.home_timeouts,
              awayTimeouts: data.game_state.away_timeouts,
              humanTeamId: data.game_state.human_team_id,
              cpuTeamId: data.game_state.cpu_team_id,
              humanIsHome: data.game_state.human_is_home,
              playerOffense: data.game_state.player_offense,
              playLog: replayData.play_history || [],
              playLogVersion: (get().playLogVersion || 0) + 1,
              isKickoff: data.game_state.is_kickoff || false,
              halftimePending: data.game_state.halftime_pending || false,
              untimedDownPending: data.game_state.untimed_down_pending === true,
              twoMinuteWarningCalled: data.game_state.two_minute_warning_called === true,
              twoMinuteWarningHalf: null,
              pendingPat: data.game_state.pending_pat || false,
              pendingTryQuarter: data.game_state.pending_try_quarter ?? null,
              currentSeason: data.game_state.season || replayData.season || '1983',
              coachAvailable: data.game_state.coach_available === true,
              coachAssist: data.game_state.coach_assist || 'off',
              coachPanelHidden: data.game_state.coach_panel_hidden === true,
              coachBriefing: data.game_state.coach_briefing || null,
              defaultPlay: data.game_state.default_play ?? null,
              defaultLabel: data.game_state.default_label ?? null,
              defaultSource: data.game_state.default_source || 'classic',
              clockTip: data.game_state.clock_tip || '',
              fieldGoalAdvice: data.game_state.field_goal_advice || null,
            });
            return data;
          });
      }
      return Promise.reject(new Error('No saved replay found'));
    } catch (err) {
      return Promise.reject(err);
    }
  },
  
  clearReplay: () => {
    try {
      localStorage.removeItem('paydirt_replay');
    } catch {
      // Ignore
    }
  },
}))
