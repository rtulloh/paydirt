import { sessionPersistence } from '../../runtime/sessionPersistence';
import { gameFetch, browserMode, saveCurrentSession } from '../../runtime/gameFetch';
import React, { useEffect, useState, useRef } from 'react';
import Scoreboard from '../Scoreboard/Scoreboard';
import FootballField from '../Field/FootballField';
import DiceDisplay from '../Dice/DiceDisplay';
import OffensePlays from '../Plays/OffensePlays';
import DefensePlays from '../Plays/DefensePlays';
import PenaltyDecisionPanel from './PenaltyDecisionPanel';
import EndZoneInterceptionPanel from './EndZoneInterceptionPanel';
import PATChoicePanel from './PATChoicePanel';
import CpuDecisionPanel from './CpuDecisionPanel';
import PuntOptionsPanel from './PuntOptionsPanel';
import FieldGoalWarningPanel from './FieldGoalWarningPanel';
import PlayModifiers from './PlayModifiers';
import GamePlayArea from './GamePlayArea';
import GameControls from './GameControls.tsx';
import Halftime from './Halftime';
import OvertimeAnnouncement from './OvertimeAnnouncement';
import ChartViewer from './ChartViewer';
import CoachBriefing from './CoachBriefing';
import ScoutingDrawer from './ScoutingDrawer';
import { useGameStore } from '../../store/gameStore';
import { checkPendingPat, deriveKickoffTeams, derivePlayLogTeams } from '../../utils/gameFlowLogic';
import { API_BASE } from '../../config';

const BLACK_DIE = [1, 1, 2, 2, 3, 3];
const WHITE_DIE = [0, 1, 2, 3, 4, 5];
const RED_DIE = [1, 1, 1, 2, 2, 3];
const GREEN_DIE = [0, 0, 0, 0, 1, 2];
const DICE_ROLL_DURATION_MS = 900;
const randomFrom = (arr) => arr[Math.floor(Math.random() * arr.length)];

function fourthDownOpponentLabel(homeTeam, awayTeam, humanIsHome) {
  if (humanIsHome !== true && humanIsHome !== false) return null;
  const opponent = humanIsHome ? awayTeam : homeTeam;
  if (!opponent) return null;
  const name = typeof opponent.name === 'string' ? opponent.name.trim() : '';
  const shortName = typeof opponent.short_name === 'string' ? opponent.short_name.trim() : '';
  const id = typeof opponent.id === 'string' ? opponent.id.trim() : '';
  const teamName = name || shortName || id;
  if (!teamName) return null;
  const homeSeason = homeTeam?.season != null ? String(homeTeam.season).trim() : '';
  const awaySeason = awayTeam?.season != null ? String(awayTeam.season).trim() : '';
  const opponentSeason = opponent.season != null ? String(opponent.season).trim() : '';
  const mixedSeason = homeSeason && awaySeason && homeSeason !== awaySeason;
  if (mixedSeason && name && opponentSeason) {
    return `${opponentSeason} ${name}`;
  }
  return teamName;
}

const PlayingPhase = () => {
  const store = useGameStore();
  const {
    gameId,
    homeTeam,
    awayTeam,
    homeScore,
    awayScore,
    quarter,
    timeRemaining,
    possession,
    ballPosition,
    fieldPosition,
    down,
    yardsToGo,
    homeTimeouts,
    awayTimeouts,
    humanIsHome,
    playerOffense,
    humanPlaySelected,
    setHumanPlay,
    updateGameState,
    setGamePhase,
    cpuFourthDownDecision,
    clearCpuFourthDownDecision,
    setCpuFourthDownDecision,
    pendingDefensePlay,
    setPendingDefensePlay,
    clearPendingDefensePlay,
    pendingCpuFourthDown,
    setPendingCpuFourthDown,
    clearPendingCpuFourthDown,
    executing,
    lastResult,
    isRolling,
    diceResult,
    playLog,
    addToPlayLog,
    showCpuDecision,
    showPatChoice,
    patResult,
    canGoForTwo,
    cpuShouldGoForTwo,
    showPenaltyChoice,
    pendingPenaltyData,
    isKickoff,
    kickoffOnsideEligible,
    kickoffOnsideReason,
    halftimePending,
    untimedDownPending,
    twoMinuteWarningHalf,
    overtimePending,
    otCoinTossPending,
    otDecisionType,
    otChoiceTeam,
    otRules,
    setIsKickoff,
    pendingPat,
    pendingTryQuarter,
    setPendingPat,
    isOvertime,
    otPeriod,
    selectedModifier,
    noHuddleMode,
    clearModifiers,
    gameOver,
    coachAvailable,
    coachAssist,
    coachPanelHidden,
    coachBriefing,
    defaultPlay,
    clockTip,
    fieldGoalAdvice,
  } = store;

  const [localLastResult, setLocalLastResult] = useState(null);
  const [saveFeedback, setSaveFeedback] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [localDiceResult, setLocalDiceResult] = useState(null);
  const [localIsRolling, setLocalIsRolling] = useState(false);
  const [localShowPatChoice, setLocalShowPatChoice] = useState(false);
  const [localPatResult, setLocalPatResult] = useState(null);
  const [scoringTeamIsPlayer, setScoringTeamIsPlayer] = useState(false);
  const [localShowPenaltyChoice, setLocalShowPenaltyChoice] = useState(() => store.restoredPendingResult?.pending_penalty_decision === true);
  const [localPendingPenaltyData, setLocalPendingPenaltyData] = useState(() => store.restoredPendingResult?.pending_penalty_decision ? store.restoredPendingResult : null);
  const [localShowEndZoneChoice, setLocalShowEndZoneChoice] = useState(() => store.restoredPendingResult?.pending_end_zone_interception_return_decision === true);
  const [localPendingEndZoneData, setLocalPendingEndZoneData] = useState(() => store.restoredPendingResult?.pending_end_zone_interception_return_decision ? store.restoredPendingResult : null);
  const [homeScoreFlash, setHomeScoreFlash] = useState(false);
  const [awayScoreFlash, setAwayScoreFlash] = useState(false);
  const prevScoresRef = useRef({ homeScore: undefined, awayScore: undefined });
  const [localExecuting, setLocalExecuting] = useState(false);
  const [showPuntOptions, setShowPuntOptions] = useState(false);
  const [pendingPuntPlay, setPendingPuntPlay] = useState(null);
  const [showFieldGoalWarning, setShowFieldGoalWarning] = useState(false);
  const [isKickPlay, setIsKickPlay] = useState(false);
  const [cpuGoingForIt, setCpuGoingForIt] = useState(false);
  const [cpuDecisionRetry, setCpuDecisionRetry] = useState(0);
  const cpuDecisionPendingRef = useRef(false);
  const [showHalftime, setShowHalftime] = useState(false);
  const [showOvertime, setShowOvertime] = useState(false);
  // The overtime coin toss lives on the announcement card until possession is set.
  const [otToss, setOtToss] = useState(null);
  const otCardDismissedRef = useRef(false);
  const [showScouting, setShowScouting] = useState(false);
  const [coachBusy, setCoachBusy] = useState(false);
  const coachBusyRef = useRef(false);
  const halftimeShownRef = useRef(false);
  const halftimeAcknowledgedRef = useRef(false);
  const normalPlayBlocked = halftimePending || showHalftime || overtimePending || otCoinTossPending || showOvertime || isKickoff || gameOver;
  const coachingOn = coachAvailable === true && coachAssist !== 'off';
  const coachBlocked = gameOver || isKickoff || pendingPat || halftimePending || showHalftime
    || overtimePending || otCoinTossPending || showOvertime || localShowPatChoice || localShowPenaltyChoice
    || localShowEndZoneChoice || showCpuDecision || pendingCpuFourthDown;
  const showBriefing = Boolean(
    coachingOn && coachBriefing && coachBriefing.auto_open !== false && !coachBlocked && !coachPanelHidden
  );
  const activeDefaultPlay = coachingOn ? defaultPlay : null;
  const activeCoachSuggestions = coachingOn && coachAssist === 'full' && coachBriefing?.side === 'offense'
    ? (Array.isArray(coachBriefing.suggestions) ? coachBriefing.suggestions : [])
    : [];
  // A click callback may predate the render that displays the halftime overlay.
  const blocksNormalPlay = () => {
    const current = useGameStore.getState();
    return normalPlayBlocked || current.halftimePending || current.overtimePending
      || current.otCoinTossPending || current.isKickoff || current.gameOver;
  };
  const cpuPatInFlightRef = useRef(false);
  const [saveRecovery, setSaveRecovery] = useState(0);
  useEffect(() => {
    const recovered = event => {
      if (event.detail?.status === 'saved' && !sessionPersistence.getFailure()) {
        setSaveRecovery(value => value + 1);
      }
    };
    window.addEventListener('paydirt-save-status', recovered);
    return () => window.removeEventListener('paydirt-save-status', recovered);
  }, []);

  // Consume the restored presentation once; local choice state then follows API results.
  useEffect(() => { useGameStore.setState({ restoredPendingResult: null }); }, []);
  useEffect(() => {
    if (!fieldGoalAdvice?.warning) setShowFieldGoalWarning(false);
  }, [fieldGoalAdvice?.warning]);
  useEffect(() => {
    setShowFieldGoalWarning(false);
  }, [possession, down, ballPosition]);

  // Every API path publishes the engine's final flag through the store.
  // Keep an outstanding PAT/decision or final result on screen until acknowledged.
  useEffect(() => {
    if (gameOver && !pendingPat && !localExecuting && !localShowPenaltyChoice
      && !localShowEndZoneChoice && !localLastResult) {
      setGamePhase('gameOver');
    }
  }, [gameOver, pendingPat, localExecuting, localShowPenaltyChoice, localShowEndZoneChoice,
    localLastResult, setGamePhase]);
  // Halftime is an engine fact (first half over, second-half kickoff still owed).
  // Show it once per transition, after any outstanding try or penalty decision.
  useEffect(() => {
    if (!halftimePending) {
      halftimeShownRef.current = false;
      halftimeAcknowledgedRef.current = false;
      return;
    }
    if (!halftimeShownRef.current && !pendingPat && !localShowPenaltyChoice && !localShowEndZoneChoice && !localExecuting) {
      halftimeShownRef.current = true;
      setShowHalftime(true);
    }
  }, [halftimePending, pendingPat, localShowPenaltyChoice, localShowEndZoneChoice, localExecuting]);
  // Overtime is announced once the engine opens it and stays up through the
  // toss, later-period choice, and result until the player continues or chooses.
  const overtimeDecisionPending = overtimePending || otCoinTossPending;
  useEffect(() => {
    if (!overtimeDecisionPending && !otToss) {
      otCardDismissedRef.current = false;
      setShowOvertime(false);
      setOtToss(null);
      return;
    }
    if (!otCardDismissedRef.current && !pendingPat && !localShowPenaltyChoice && !localShowEndZoneChoice) {
      setShowOvertime(true);
    }
  }, [overtimeDecisionPending, otToss, pendingPat, localShowPenaltyChoice, localShowEndZoneChoice]);

  useEffect(() => {
    otCardDismissedRef.current = false;
    setOtToss(null);
  }, [otPeriod]);

  const resolveOvertimeToss = async (body) => {
    if (!gameId || localExecuting) return;
    setLocalExecuting(true);
    setActionError(null);
    try {
      const res = await gameFetch(`${API_BASE}/api/game/overtime/coin-toss`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ game_id: gameId, ...body }),
      });
      if (!res.ok) throw new Error(await res.text());
      const data = await res.json();
      updateGameState(data.game_state);
      if (data.choice_required) {
        // Stay on the card for the winner's receive/kick choice.
        otCardDismissedRef.current = false;
        setOtToss({
          coinResult: data.coin_result ?? null,
          playerWonToss: data.player_won_toss === true,
          choiceRequired: true,
        });
        return;
      }
      if (data.coin_result) {
        // A lost toss keeps its result visible until CONTINUE opens the kickoff.
        otCardDismissedRef.current = false;
        setOtToss({
          coinResult: data.coin_result,
          playerWonToss: data.player_won_toss === true,
          choiceRequired: false,
        });
        return;
      }
      // A later-period choice has no coin result; close on the resolved state.
      otCardDismissedRef.current = true;
      setOtToss(null);
      setShowOvertime(false);
    } catch (err) {
      setActionError(err.message || 'The overtime coin toss failed. Please try again.');
    } finally {
      setLocalExecuting(false);
    }
  };

  const handleOvertimeCall = (call) => {
    // The screen owns the visible flip so the server agrees with what is shown.
    const coinResult = Math.random() > 0.5 ? 'heads' : 'tails';
    void resolveOvertimeToss({ call, coin_result: coinResult });
  };

  const handleOvertimeChoice = (choice) => {
    void resolveOvertimeToss({ choice });
  };

  const handleOvertimeContinue = () => {
    const humanSide = humanIsHome ? 'home' : 'away';
    if (!otToss && otDecisionType === 'choice' && otChoiceTeam && otChoiceTeam !== humanSide) {
      void resolveOvertimeToss({});
      return;
    }
    otCardDismissedRef.current = true;
    setOtToss(null);
    setShowOvertime(false);
  };
  // Sync pendingPat from store to local state to show PAT panel
  // Only show if player scored (CPU auto-handles their own PAT)
  useEffect(() => {
    if (pendingPat && !localShowPatChoice && !localShowPenaltyChoice && !localShowEndZoneChoice) {
      // Check if scoring team is the player (not CPU)
      // When player is on offense and pendingPat, they scored
      // When player is on defense and pendingPat, CPU scored (auto-handled)
      const playerScored = playerOffense; // If player has ball, they scored
      if (playerScored) {
        setLocalShowPatChoice(true);
        setScoringTeamIsPlayer(true); // Player scored, so they should see PAT options
      }
    }
  }, [pendingPat, localShowPatChoice, playerOffense, localShowPenaltyChoice, localShowEndZoneChoice]);

  // Auto-clear transient result state for non-special plays after 2 seconds.
  // A game-ending result stays until the player acknowledges it.
  useEffect(() => {
    if (localLastResult && !localExecuting && !localShowPatChoice && !localShowPenaltyChoice && !localShowEndZoneChoice) {
      const isSpecial = localLastResult?.turnover || localLastResult?.touchdown || 
                        localLastResult?.safety || localLastResult?.pending_penalty_decision;
      const isFinalResult = gameOver && !pendingPat;
      
      if (!isSpecial && !isFinalResult) {
        const timer = setTimeout(() => {
          setLocalLastResult(null);
          // Don't clear dice - keep them visible for aesthetics
          setHumanPlay(null);
        }, 2000);
        return () => clearTimeout(timer);
      }
    }
  }, [localLastResult, localExecuting, localShowPatChoice, localShowPenaltyChoice,
    localShowEndZoneChoice, gameOver, pendingPat]);

  // Check for 4th down CPU decision when player is on defense
  useEffect(() => {
    // FLOW-026: the engine waits for the end-zone return choice and would reject
    // a new snap, so no coaching query or kick panel may start while it is open.
    if (localShowEndZoneChoice || localShowPenaltyChoice || overtimeDecisionPending || showOvertime || sessionPersistence.getFailure()) return;
    if (!gameId || localExecuting || isKickoff || gameOver || pendingPat || halftimePending || showHalftime) return;
    if (playerOffense) return;  // Player is on offense, no special handling needed
    if (down !== 4) return;  // Not 4th down
    if (pendingCpuFourthDown) return;  // Already awaiting CPU decision
    if (cpuGoingForIt) return;  // Use the engine decision already received
    
    // Clear any previous CPU decision
    clearPendingCpuFourthDown();
    
    // One request owns this rendered situation. Discard its response after
    // navigation or a newer engine state, including a possession change.
    let active = true;
    cpuDecisionPendingRef.current = true;
    const checkCpuDecision = async () => {
      try {
        const res = await gameFetch(`${API_BASE}/api/game/cpu-4th-down-decision/${gameId}`);
        if (res.ok) {
          const decision = await res.json();
          if (!active) return;
          if (decision.decision === 'go_for_it') {
            // CPU going for it - player needs to pick defense
            setCpuGoingForIt(true);
            // Don't set pendingCpuFourthDown, let player pick defense
          } else {
            // CPU punts or kicks FG - set pending, show panel
            setPendingCpuFourthDown(decision);
            setCpuGoingForIt(false);
          }
        }
      } catch (err) {
        if (active) console.error('Failed to get CPU 4th down decision:', err);
      } finally {
        if (active) cpuDecisionPendingRef.current = false;
      }
    };
    
    checkCpuDecision();
    return () => {
      active = false;
      cpuDecisionPendingRef.current = false;
    };
  }, [gameId, localExecuting, isKickoff, gameOver, pendingPat, halftimePending, showHalftime,
      localShowEndZoneChoice, localShowPenaltyChoice, playerOffense, down, quarter, timeRemaining, ballPosition, yardsToGo,
      homeScore, awayScore, homeTimeouts, awayTimeouts, cpuGoingForIt, cpuDecisionRetry,
      pendingCpuFourthDown, overtimeDecisionPending, showOvertime,
      clearPendingCpuFourthDown, setPendingCpuFourthDown, saveRecovery]);

  // Clear cpuGoingForIt when down changes away from 4th, possession changes, kickoff, halftime, or game over
  useEffect(() => {
    if (down !== 4 || playerOffense || isKickoff || showHalftime || gameOver) {
      setCpuGoingForIt(false);
    }
  }, [down, playerOffense, isKickoff, showHalftime, gameOver]);

  // Clear CPU fourth down states during kickoff/halftime/game over
  useEffect(() => {
    if (isKickoff || showHalftime || gameOver || overtimeDecisionPending || showOvertime) {
      clearCpuFourthDownDecision();
      clearPendingCpuFourthDown();
    }
  }, [isKickoff, showHalftime, gameOver, overtimeDecisionPending, showOvertime,
      clearCpuFourthDownDecision, clearPendingCpuFourthDown]);

  // Flash scoreboard when home team scores
  useEffect(() => {
    if (homeScoreFlash) {
      const timer = setTimeout(() => setHomeScoreFlash(false), 1500);
      return () => clearTimeout(timer);
    }
  }, [homeScoreFlash]);

  // Flash scoreboard when away team scores
  useEffect(() => {
    if (awayScoreFlash) {
      const timer = setTimeout(() => setAwayScoreFlash(false), 1500);
      return () => clearTimeout(timer);
    }
  }, [awayScoreFlash]);

  // Track score changes to trigger flash effects
  useEffect(() => {
    const prevScores = prevScoresRef.current;
    if (prevScores.homeScore !== undefined && homeScore > prevScores.homeScore) {
      setHomeScoreFlash(true);
    }
    if (prevScores.awayScore !== undefined && awayScore > prevScores.awayScore) {
      setAwayScoreFlash(true);
    }
    prevScoresRef.current = { homeScore, awayScore };
  }, [homeScore, awayScore]);

  const handleKickoff = async (onside = false) => {
    if (!gameId || localExecuting || localShowEndZoneChoice || localShowPenaltyChoice ||
        showHalftime || (halftimePending && !halftimeAcknowledgedRef.current)) return;
    setLocalExecuting(true);
    setActionError(null);
    setLocalLastResult(null);
    setLocalDiceResult(null);
    setLocalIsRolling(false);
    setIsKickPlay(true);
    
    // Clear any lingering CPU 4th down decision UI
    clearCpuFourthDownDecision();
    clearPendingCpuFourthDown();
    
    try {
      await new Promise(resolve => setTimeout(resolve, 500));
      setLocalIsRolling(true);
      
      // Kickoff dice animation - update values every 100ms for rolling effect
      const rollInterval = setInterval(() => {
        setLocalDiceResult({
          offenseRoll: {
            black: randomFrom(BLACK_DIE),
            white1: randomFrom(WHITE_DIE),
            white2: randomFrom(WHITE_DIE),
          },
          defenseRoll: {
            red: randomFrom(RED_DIE),
            green: randomFrom(GREEN_DIE),
          },
          result: 0,
        });
      }, 100);
      
      await new Promise(resolve => setTimeout(resolve, DICE_ROLL_DURATION_MS));
      clearInterval(rollInterval);
      
      const res = await gameFetch(`${API_BASE}/api/game/kickoff`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          game_id: gameId,
          onside,
        })
      });
      
      if (!res.ok) throw new Error(await res.text());
      if (res.ok) {
        const data = await res.json();
        
        // Check for pending penalty decision on kickoff
        if (data.result && data.result.pending_penalty_decision && data.result.penalty_choice) {
          setLocalPendingPenaltyData(data.result);
          setLocalShowPenaltyChoice(true);
          setLocalIsRolling(false);
          setLocalExecuting(false);
          setIsKickoff(false);  // The kick is in the air; the decision comes next.
          return;
        }
        
        setLocalLastResult(data.result);
        updateGameState(data.game_state);
        setLocalIsRolling(false);
        setLocalExecuting(false);  // Enable play buttons after kickoff
        setIsKickoff(false);
        
        // Use actual dice from backend response
        const offDice = data.dice_details?.offense;
        const defDice = data.dice_details?.defense;
        
        // Update local dice result to show actual dice from backend
        if (offDice || defDice) {
          setLocalDiceResult({
            offenseRoll: offDice,
            defenseRoll: defDice,
            result: data.result.yards || 0,
          });
        }
        
        // Log the kickoff
        // Uses shared deriveKickoffTeams — if this function is removed, tests will fail
        const { kickingTeam, receivingTeam } = deriveKickoffTeams(
          data.game_state.possession, homeTeam, awayTeam, possession
        );
        const logTeams = derivePlayLogTeams({
          possession: data.game_state.possession,
          homeTeam,
          awayTeam,
          humanIsHome: data.game_state.human_is_home ?? humanIsHome,
        });
        
        addToPlayLog({
          quarter: data.game_state.quarter,
          timeRemaining: data.game_state.time_remaining,
          down: 1,
          yardsToGo: 10,
          ballPosition,
          lineOfScrimmage: ballPosition,
          fieldPosition,
          offenseTeam: kickingTeam,
          defenseTeam: receivingTeam,
          homeTeamAbbrev: logTeams.homeTeamAbbrev,
          awayTeamAbbrev: logTeams.awayTeamAbbrev,
          playerTeam: logTeams.playerTeam,
          humanIsHome: data.game_state.human_is_home ?? humanIsHome,
          offensePlay: 'KO',
          defensePlay: 'KR',
          offenseCall: data.offense_call,
          defenseCall: data.defense_call,
          offenseDice: offDice ? {
            black: offDice.black,
            white1: offDice.white1,
            white2: offDice.white2,
            total: offDice.total
          } : null,
          defenseDice: defDice ? {
            red: defDice.red,
            green: defDice.green,
            total: defDice.total
          } : null,
          description: data.result.description,
          narrative: data.result.narrative,
          trace: data.result.trace,
          yards: data.result.yards || 0,
          newPosition: data.game_state.ball_position,
          newFieldPosition: data.game_state.field_position,
          scoreChange: data.result.touchdown ? `SCORE! ${data.game_state.home_score}-${data.game_state.away_score}` : null,
        });
      }
    } catch (err) {
      console.error('Failed to perform kickoff:', err);
      setActionError(err.message || 'The action failed. Please try again.');
    } finally {
      setLocalIsRolling(false);
      setLocalExecuting(false);
    }
  };

  const commitTryOutcome = async (gameState, isKickoff, sessionGameId) => {
    if (!gameState || !sessionGameId || useGameStore.getState().gameId !== sessionGameId) return;
    useGameStore.setState((state) => ({
      homeScore: gameState.home_score ?? state.homeScore,
      awayScore: gameState.away_score ?? state.awayScore,
    }));
    await new Promise(r => setTimeout(r, 2000));
    if (useGameStore.getState().gameId !== sessionGameId) return;
    updateGameState(gameState);
    if (typeof isKickoff === 'boolean') setIsKickoff(isKickoff);
  };

  const handlePatKick = async () => {
    if (!gameId || localExecuting || localShowEndZoneChoice) return;
    setLocalExecuting(true);
    setActionError(null);
    try {
      const res = await gameFetch(`${API_BASE}/api/game/extra-point`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          game_id: gameId,
          player_play: 'XP',
        })
      });
      if (!res.ok) throw new Error(await res.text());
      if (res.ok) {
        const data = await res.json();
        setLocalPatResult({
          type: 'extra_point',
          success: data.success,
          description: data.description,
        });
        await commitTryOutcome(data.game_state, data.is_kickoff, gameId);
        setLocalPatResult(null);
        setLocalShowPatChoice(false);
        setLocalLastResult(null);
      }
    } catch (err) {
      console.error('Failed to attempt extra point:', err);
      setActionError(err.message || 'The action failed. Please try again.');
    } finally {
      setLocalExecuting(false);
    }
  };

  const handlePatTwoPoint = async (play) => {
    if (!gameId || localExecuting || localShowEndZoneChoice || !/^[1-9]$/.test(play || '')) return;
    setLocalExecuting(true);
    setActionError(null);
    try {
      const res = await gameFetch(`${API_BASE}/api/game/two-point`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          game_id: gameId,
          offense_play: play,
          defense_play: 'A',
        })
      });
      if (!res.ok) throw new Error(await res.text());
      if (res.ok) {
        const data = await res.json();
        setLocalPatResult({
          type: 'two_point',
          success: data.result.conversion_success,
          description: data.result.description,
        });
        await commitTryOutcome(data.game_state, undefined, gameId);
        setLocalPatResult(null);
        setLocalLastResult(null);
        setLocalShowPatChoice(false);
      }
    } catch (err) {
      console.error('Failed to attempt two-point conversion:', err);
      setActionError(err.message || 'The action failed. Please try again.');
    } finally {
      setLocalExecuting(false);
    }
  };

  const handleCpuPat = async () => {
    // CPU PAT is auto-handled by backend
    setLocalShowPatChoice(false);
  };

  const handleCpuTwoPoint = async () => {
    // CPU two-point is auto-handled by backend
    setLocalShowPatChoice(false);
  };

  const handleCpuPatAuto = async (gid) => {
    // CPU scored — auto-attempt extra point, show result then kickoff
    if (!gid || localShowEndZoneChoice || localShowPenaltyChoice || sessionPersistence.getFailure()) return;
    let acknowledged = false;
    setLocalExecuting(true);
    setActionError(null);
    try {
      const res = await gameFetch(`${API_BASE}/api/game/extra-point`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          game_id: gid,
          player_play: 'XP',
        })
      });
      if (!res.ok) throw new Error('CPU extra point was not accepted.');
      acknowledged = true;
      if (res.ok) {
        const data = await res.json();
        if (useGameStore.getState().gameId !== gid) return;
        setLocalPatResult({
          type: 'extra_point',
          success: data.success,
          description: data.description,
        });

        // Add PAT to play log. The try belongs to the scoring team; the POST
        // response has already armed the kickoff (and may flip possession at
        // halftime), so capture the try's sides from the pre-try control state.
        const homeAbbrev = homeTeam?.short_name || 'HOME';
        const awayAbbrev = awayTeam?.short_name || 'AWAY';
        const scoringIsHome = playerOffense ? humanIsHome : !humanIsHome;
        const scoringTeam = scoringIsHome ? homeAbbrev : awayAbbrev;
        addToPlayLog({
          quarter: data.game_state.quarter,
          timeRemaining: data.game_state.time_remaining,
          down: 1,
          yardsToGo: 10,
          ballPosition: null,
          lineOfScrimmage: null,
          fieldPosition: null,
          offenseTeam: scoringTeam,
          defenseTeam: scoringIsHome ? awayAbbrev : homeAbbrev,
          homeTeamAbbrev: homeAbbrev,
          awayTeamAbbrev: awayAbbrev,
          playerTeam: humanIsHome ? homeAbbrev : awayAbbrev,
          humanIsHome,
          offensePlay: 'XP',
          defensePlay: '-',
          offenseCall: data.offense_call,
          defenseCall: data.defense_call,
          description: data.description,
          narrative: data.narrative,
          trace: data.trace,
          headline: data.success ? 'Extra Point GOOD' : 'Extra Point NO GOOD',
          yards: 0,
          scoreChange: data.success ? `SCORE! ${data.new_score_home}-${data.new_score_away}` : null,
        });

        await commitTryOutcome(data.game_state, data.is_kickoff, gid);
        setLocalPatResult(null);
        setLocalLastResult(null);
      }
    } catch (err) {
      if (!acknowledged) cpuPatInFlightRef.current = false;
      console.error('Failed to auto-attempt CPU extra point:', err);
      setActionError(err.message || 'The automatic try failed. Please retry after resolving the error.');
    } finally {
      setLocalExecuting(false);
    }
  };

  useEffect(() => {
    if (!pendingPat) {
      cpuPatInFlightRef.current = false;
      return;
    }
    if (playerOffense || cpuPatInFlightRef.current || localShowPenaltyChoice || localShowEndZoneChoice || sessionPersistence.getFailure()) {
      return;
    }

    cpuPatInFlightRef.current = true;
    void handleCpuPatAuto(gameId);
  }, [gameId, pendingPat, playerOffense, localShowPenaltyChoice, localShowEndZoneChoice, saveRecovery]);

  const handleNewGame = () => {
    // Reset game state
    const { reset } = useGameStore.getState();
    reset();
    // Set phase to team select
    const { setGamePhase } = useGameStore.getState();
    setGamePhase('teamSelect');
  };

  const handleReturnToMenu = () => {
    const { reset, setGamePhase } = useGameStore.getState();
    reset();
    setGamePhase('menu');
  };

  const handleSaveGame = async () => {
    if (!gameId || localExecuting) return;
    setSaveFeedback(null);
    try {
      await saveCurrentSession(gameId);
      setSaveFeedback({error:false,message:'Game saved locally.'});
    } catch (error) {
      setSaveFeedback({error:true,message:`Could not save game: ${error.message}`});
    }
  };

  const handleSaveReplay = async () => {
    if (browserMode || localShowEndZoneChoice) return;
    if (!gameId) {
      console.error('No game ID for saving replay');
      return;
    }
    
    const { saveReplay } = useGameStore.getState();
    try {
      await saveReplay(gameId);
      alert('Replay saved! You can reload it from the menu.');
    } catch (err) {
      console.error('Failed to save replay:', err);
      alert('Failed to save replay');
    }
  };

  const executePlay = async (play, cpuPlayOverride = null, puntOptions = null) => {
    // FLOW-026: the engine owns the guard; the UI must not offer the snap either.
    if (!gameId || localExecuting || localShowEndZoneChoice || localShowPenaltyChoice || blocksNormalPlay()) return;
    
    // Store state BEFORE the play for the log
    const prePlayQuarter = quarter;
    const prePlayTimeRemaining = timeRemaining;
    const prePlayDown = down;
    const prePlayYardsToGo = yardsToGo;
    const prePlayBallPosition = ballPosition;
    const prePlayFieldPosition = fieldPosition; // Backend-calculated field position
    
    // Check if this is a kick play (P=punt, F=field goal, K=kickoff)
    // Only check offensive plays for kicks - defensive plays like 'F' (blitz) are not kicks
    const isKick = playerOffense && ['P', 'F', 'K'].includes(play.toUpperCase()) ||
                   ['P', 'F'].includes(cpuPlayOverride?.toUpperCase());
    setIsKickPlay(isKick);
    
    setLocalExecuting(true);
    setActionError(null);
    setCpuGoingForIt(false);
    setLocalLastResult(null);
    setLocalDiceResult(null);
    setLocalIsRolling(false);
    
    // Clear any lingering CPU 4th down decision UI before executing a play
    clearCpuFourthDownDecision();
    clearPendingCpuFourthDown();
    
    let cpuPlayValue = cpuPlayOverride;
    
    try {
      // Get CPU's play choice (unless already provided)
      if (!cpuPlayValue) {
        const cpuRes = await gameFetch(`${API_BASE}/api/game/cpu-play`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            game_id: gameId,
            player_play: play,
          })
        });
        
        if (cpuRes.ok) {
          const cpuData = await cpuRes.json();
          cpuPlayValue = cpuData.cpu_play;
        }
      }
      
      await new Promise(resolve => setTimeout(resolve, 300));
      
      // Roll dice animation - update values every 100ms for rolling effect
      setLocalIsRolling(true);
      const rollInterval = setInterval(() => {
        setLocalDiceResult({
          offenseRoll: {
            black: randomFrom(BLACK_DIE),
            white1: randomFrom(WHITE_DIE),
            white2: randomFrom(WHITE_DIE),
          },
          defenseRoll: {
            red: randomFrom(RED_DIE),
            green: randomFrom(GREEN_DIE),
          },
          result: 0,
        });
      }, 100);
      
      await new Promise(resolve => setTimeout(resolve, DICE_ROLL_DURATION_MS));
      clearInterval(rollInterval);
      
      // Execute the play
      const res = await gameFetch(`${API_BASE}/api/game/execute`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          game_id: gameId,
          player_play: playerOffense && selectedModifier ? play + selectedModifier : play,
          call_defensive_timeout: !playerOffense && selectedModifier === 'T',
          cpu_play: cpuPlayValue,
          short_drop: puntOptions?.short_drop || false,
          coffin_corner_yards: puntOptions?.coffin_corner_yards || 0,
          no_huddle: noHuddleMode,
        })
      });
      
      if (!res.ok) {
        const errorText = await res.text();
        console.error('Execute play error:', res.status, errorText);
        alert('Execute play failed: ' + errorText);
        setLocalIsRolling(false);
        setLocalExecuting(false);
        return;
      }
      
      if (res.ok) {
        const data = await res.json();
        // The engine retains any timeout request across a pending penalty choice.
        clearModifiers();
        
        if (data.result && data.result.pending_penalty_decision && data.result.penalty_choice) {
          setLocalPendingPenaltyData(data.result);
          setLocalShowPenaltyChoice(true);
          setLocalIsRolling(false);
          setLocalExecuting(false);
          return;
        }

        if (data.result?.pending_end_zone_interception_return_decision) {
          // The engine has located the catch; no return dice have been rolled.
          setLocalPendingEndZoneData(data.result);
          setLocalShowEndZoneChoice(true);
          setLocalIsRolling(false);
          setLocalExecuting(false);
          return;
        }
        
        setLocalLastResult(data.result);
        updateGameState(data.game_state);
        setLocalIsRolling(false);
        
        // Use dice from backend response - already calculated correctly
        const offDice = data.dice_details?.offense;
        const defDice = data.dice_details?.defense;
        const offenseDice = offDice ? {
          black: offDice.black,
          white1: offDice.white1,
          white2: offDice.white2,
          total: offDice.total
        } : null;
        const defenseDice = defDice ? {
          red: defDice.red,
          green: defDice.green,
          total: defDice.total
        } : null;
        
        // Update local dice result to show actual dice from backend
        if (offenseDice || defenseDice) {
          setLocalDiceResult({
            offenseRoll: offenseDice,
            defenseRoll: defenseDice,
            result: data.result.yards || 0,
          });
        }
        
        // Log the play with BEFORE state for down/distance, AFTER state for position
        const logTeams = derivePlayLogTeams({ possession, homeTeam, awayTeam, humanIsHome });
        const scoreChange = data.result.touchdown || data.result.safety
          ? `SCORE! ${data.game_state.home_score}-${data.game_state.away_score}`
          : null;
        
        // Use pre-play state for the play description, post-play for new position
        addToPlayLog({
          quarter: prePlayQuarter,
          timeRemaining: prePlayTimeRemaining,
          down: prePlayDown,
          yardsToGo: prePlayYardsToGo,
          ballPosition: prePlayBallPosition,
          lineOfScrimmage: prePlayBallPosition,
          fieldPosition: prePlayFieldPosition, // Pre-calculated by backend
          offenseTeam: logTeams.offenseTeam,
          defenseTeam: logTeams.defenseTeam,
          homeTeamAbbrev: logTeams.homeTeamAbbrev,
          awayTeamAbbrev: logTeams.awayTeamAbbrev,
          playerTeam: logTeams.playerTeam,
          offensePlay: playerOffense ? play : cpuPlayValue,
          defensePlay: playerOffense ? cpuPlayValue : play,
          offenseCall: data.offense_call,
          defenseCall: data.defense_call,
          offenseDice,
          defenseDice,
          description: data.result.description,
          narrative: data.result.narrative,
          trace: data.result.trace,
          commentary: data.result.commentary,
          ruleExplanation: data.result.rule_explanation,
          headline: data.result.headline,
          yards: data.result.yards || 0,
          newPosition: data.game_state.ball_position,
          newFieldPosition: data.game_state.field_position,
          scoreChange,
          turnover: data.result.turnover,
          bigPlayFactor: data.result.big_play_factor,
          humanIsHome,
          possession: logTeams.possession,
          possessionSemantics: logTeams.possessionSemantics,
        });
        
        // After a touchdown, show PAT choice instead of transitioning to kickoff
        // Uses shared checkPendingPat — if this function is removed, tests will fail
        const { isPendingPat, scoringTeamIsPlayer: scoringIsPlayer } = checkPendingPat(data.game_state);
        if (isPendingPat) {
          setScoringTeamIsPlayer(scoringIsPlayer);
          if (scoringIsPlayer) {
            // Player scored — show PAT choice panel
            setLocalShowPatChoice(true);
            setLocalExecuting(false);
            return;
          } else {
            // CPU scored — auto-attempt extra point
            setLocalExecuting(false);
            // The pending-PAT effect resolves CPU attempts after this response updates the store.
            return;
          }
        }

        // Halftime is driven by the engine's halftime_pending flag (effect above).
      }
    } catch (err) {
      console.error('Failed to execute play:', err);
      setActionError(err.message || 'The action failed. Please try again.');
    } finally {
      setLocalIsRolling(false);
      setLocalExecuting(false);
    }
  };

  const handleOffensePlay = (play) => {
    if (blocksNormalPlay()) return;
    if (localShowEndZoneChoice || localShowPenaltyChoice || showPuntOptions || showFieldGoalWarning) return;
    // Check if it's a punt - show punt options panel
    if (play === 'P' && playerOffense) {
      setPendingPuntPlay(play);
      setShowPuntOptions(true);
      return;
    }
    if (play === 'F' && playerOffense && fieldGoalAdvice?.warning) {
      setShowFieldGoalWarning(true);
      return;
    }
    executePlay(play);
  };

  const handleFieldGoalConfirm = () => {
    if (blocksNormalPlay()) return;
    if (localShowEndZoneChoice || localShowPenaltyChoice) return;
    setShowFieldGoalWarning(false);
    executePlay('F');
  };

  const handlePuntOptions = (puntOptions) => {
    if (blocksNormalPlay()) return;
    if (localShowEndZoneChoice || localShowPenaltyChoice) return;
    setShowPuntOptions(false);
    setPendingPuntPlay(null);
    executePlay('P', null, puntOptions);
  };

  const handleCpuDecisionExecute = () => {
    if (blocksNormalPlay()) return;
    if (!cpuFourthDownDecision || !pendingDefensePlay || localShowEndZoneChoice || localShowPenaltyChoice) return;
    
    // Execute the CPU's chosen play (punt or FG) with user's defense
    const cpuPlay = cpuFourthDownDecision.play;
    
    // Clear the decision state
    clearCpuFourthDownDecision();
    clearPendingDefensePlay();
    
    // Execute the play
    executePlay(pendingDefensePlay, cpuPlay);
  };

  const handleCpuFourthDownExecute = () => {
    if (blocksNormalPlay()) return;
    if (!pendingCpuFourthDown || localShowEndZoneChoice || localShowPenaltyChoice) return;
    
    const decision = pendingCpuFourthDown;
    const cpuPlay = decision.play;  // 'F' or 'P'
    
    // When CPU kicks, you're not picking a defense
    // executePlay(play, cpuPlayOverride) where:
    // - play = player's choice (offense or defense based on who's kicking)
    // - cpuPlayOverride = CPU's choice
    // Since CPU is kicking and you're on defense, pass CPU's play as first param with dummy defense
    const playerPlay = 'A';  // Dummy - doesn't matter when CPU kicks
    const cpuPlayOverride = cpuPlay;  // 'F' or 'P'
    
    // Log the CPU's decision
    const logTeams = derivePlayLogTeams({ possession, homeTeam, awayTeam, humanIsHome });
    
    addToPlayLog({
      quarter,
      timeRemaining,
      down: 4,
      yardsToGo: yardsToGo,
      ballPosition,
      fieldPosition,
      offenseTeam: logTeams.offenseTeam,
      defenseTeam: logTeams.defenseTeam,
      homeTeamAbbrev: logTeams.homeTeamAbbrev,
      awayTeamAbbrev: logTeams.awayTeamAbbrev,
      playerTeam: logTeams.playerTeam,
      humanIsHome,
      possession: logTeams.possession,
      possessionSemantics: logTeams.possessionSemantics,
      offensePlay: cpuPlay,
      defensePlay: 'A',  // Default, doesn't matter for punt/FG
      description: `4th & ${yardsToGo} - CPU ${decision.decision === 'punt' ? 'punts' : 'kicks FG'}`,
    });
    
    // Clear the pending state
    clearPendingCpuFourthDown();
    
    // Execute the play
    // play = player's defense ('A'), cpuPlayOverride = CPU's offense ('F' or 'P')
    // Backend: player_play='A' → defense, cpu_play='F' → offense (FG)
    executePlay(playerPlay, cpuPlayOverride);
  };

  const handleDefensePlay = (play) => {
    if (blocksNormalPlay()) return;
    if (!gameId || localExecuting || localShowEndZoneChoice) return;
    
    // If CPU already decided to punt/FG on 4th down, don't let player pick defense
    if (pendingCpuFourthDown) return;
    
    // Early clicks wait for the existing request. A failed request can be
    // retried, but a click must not launch a competing coaching query.
    if (down === 4 && !cpuGoingForIt) {
      if (!cpuDecisionPendingRef.current) setCpuDecisionRetry(value => value + 1);
      return;
    }
    
    executePlay(play);
  };

  const handlePenaltyDecision = async (acceptPenalty, penaltyIndex = 0) => {
    if (localExecuting || localShowEndZoneChoice) return;
    // Clear any CPU fourth down decision states
    clearCpuFourthDownDecision();
    clearPendingCpuFourthDown();
    
    if (!gameId) {
      console.error('No game ID for penalty decision');
      return;
    }
    
    setLocalExecuting(true);
    setActionError(null);
    try {
      const body = {
        game_id: gameId,
        penalty_index: Number(penaltyIndex) || 0,
        accept_penalty: Boolean(acceptPenalty),
      };
      
      const res = await gameFetch(`${API_BASE}/api/game/penalty-decision`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      
      if (res.ok) {
        const data = await res.json();
        if (data.result?.pending_penalty_decision && data.result.penalty_choice) {
          setLocalPendingPenaltyData(data.result);
          setLocalShowPenaltyChoice(true);
          return;
        }
        setLocalShowPenaltyChoice(false);
        setLocalPendingPenaltyData(null);
        setLocalLastResult(data.result);
        updateGameState(data.game_state);

        if (data.result?.pending_end_zone_interception_return_decision) {
          setLocalPendingEndZoneData(data.result);
          setLocalShowEndZoneChoice(true);
          return;
        }
        
        // Log the penalty decision play. On a scrimmage snap the entry belongs
        // to the team that snapped, so use the still-pre-snap store possession
        // (a pending decision does not call updateGameState). A kickoff-return
        // penalty instead treats the receiving team as the offense, which is
        // the engine's post-kick possession. Label from possession rather than
        // from who called the play.
        const penaltyIsKickoff = data.result?.play_type === 'kickoff';
        const penaltyPossession = penaltyIsKickoff ? data.game_state.possession : possession;
        const logTeams = derivePlayLogTeams({
          possession: penaltyPossession,
          homeTeam,
          awayTeam,
          humanIsHome,
        });
        
        addToPlayLog({
          quarter: data.game_state.quarter,
          timeRemaining: data.game_state.time_remaining,
          down: data.game_state.down,
          yardsToGo: data.game_state.yards_to_go,
          ballPosition: data.game_state.ball_position,
          lineOfScrimmage: data.game_state.ball_position,
          fieldPosition: data.game_state.field_position,
          newFieldPosition: data.game_state.field_position,
          offenseTeam: logTeams.offenseTeam,
          defenseTeam: logTeams.defenseTeam,
          homeTeamAbbrev: logTeams.homeTeamAbbrev,
          awayTeamAbbrev: logTeams.awayTeamAbbrev,
          playerTeam: logTeams.playerTeam,
          humanIsHome,
          possession: logTeams.possession,
          possessionSemantics: logTeams.possessionSemantics,
          offensePlay: data.offense_play || 'PENALTY',
          defensePlay: data.defense_play || 'CPU',
          offenseCall: data.offense_call,
          defenseCall: data.defense_call,
          description: data.result.description || 'Penalty decision',
          narrative: data.result.narrative,
          trace: data.result.trace,
          commentary: data.result.commentary,
          ruleExplanation: data.result.rule_explanation,
          yards: data.result.yards || 0,
          newPosition: data.game_state.ball_position,
        });
      } else {
        const error = await res.text();
        throw new Error(error || `Penalty decision failed (${res.status}).`);
      }
    } catch (err) {
      console.error('Failed to handle penalty decision:', err);
      setActionError(err.message || 'The penalty decision failed. Please try again.');
    } finally {
      setLocalExecuting(false);
    }
  };

  const handleEndZoneInterceptionDecision = async (attemptReturn) => {
    if (!gameId || localExecuting) return;

    const prePlay = {
      quarter,
      timeRemaining,
      down,
      yardsToGo,
      ballPosition,
      fieldPosition,
      playerOffense,
      possession,
    };
    setLocalExecuting(true);
    try {
      const res = await gameFetch(`${API_BASE}/api/game/end-zone-interception-decision`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ game_id: gameId, attempt_return: Boolean(attemptReturn) }),
      });
      if (!res.ok) {
        const error = await res.text();
        console.error('End-zone interception decision failed:', res.status, error);
        return;
      }
      const data = await res.json();
      setLocalShowEndZoneChoice(false);
      setLocalPendingEndZoneData(null);
      updateGameState(data.game_state);
      setLocalLastResult(data.result);
      setLocalDiceResult(null);

      const logTeams = derivePlayLogTeams({
        possession: prePlay.possession,
        homeTeam,
        awayTeam,
        humanIsHome,
      });
      addToPlayLog({
        quarter: prePlay.quarter,
        timeRemaining: prePlay.timeRemaining,
        down: prePlay.down,
        yardsToGo: prePlay.yardsToGo,
        ballPosition: prePlay.ballPosition,
        lineOfScrimmage: prePlay.ballPosition,
        fieldPosition: prePlay.fieldPosition,
        offenseTeam: logTeams.offenseTeam,
        defenseTeam: logTeams.defenseTeam,
        homeTeamAbbrev: logTeams.homeTeamAbbrev,
        awayTeamAbbrev: logTeams.awayTeamAbbrev,
        playerTeam: logTeams.playerTeam,
        offensePlay: data.offense_play || 'INT',
        defensePlay: data.defense_play || 'RET',
        offenseCall: data.offense_call,
        defenseCall: data.defense_call,
        description: data.result.description,
        narrative: data.result.narrative,
        trace: data.result.trace,
        ruleExplanation: data.result.rule_explanation,
        yards: data.result.yards || 0,
        newPosition: data.game_state.ball_position,
        newFieldPosition: data.game_state.field_position,
        turnover: data.result.turnover,
        humanIsHome,
        possession: logTeams.possession,
        possessionSemantics: logTeams.possessionSemantics,
      });
    } catch (err) {
      console.error('Failed to handle end-zone interception decision:', err);
    } finally {
      setLocalExecuting(false);
    }
  };

  const handleCallTimeout = async () => {
    if (blocksNormalPlay()) return;
    if (!gameId || localExecuting || localShowEndZoneChoice) return;
    // Check if human has timeouts
    const humanTimeouts = humanIsHome ? homeTimeouts : awayTimeouts;
    if (humanTimeouts <= 0) return;
    
    setLocalExecuting(true);
    try {
      const res = await gameFetch(`${API_BASE}/api/game/timeout`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ game_id: gameId })
      });
      
      if (res.ok) {
        const data = await res.json();
        updateGameState(data.game_state);
        // Log the timeout
        const teamAbbr = humanIsHome ? (homeTeam?.abbreviation || 'HOME') : (awayTeam?.abbreviation || 'AWAY');
        addToPlayLog({
          quarter: data.game_state.quarter,
          timeRemaining: data.game_state.time_remaining,
          down: down,
          yardsToGo: yardsToGo,
          ballPosition: ballPosition,
          offenseTeam: teamAbbr,
          defenseTeam: '',
          playerTeam: teamAbbr,
          offensePlay: 'TO',
          defensePlay: '-',
          description: `${teamAbbr} calls timeout`,
          yards: 0,
          turnover: false,
        });
      } else {
        const error = await res.text();
        console.error('Timeout failed:', res.status, error);
      }
    } catch (err) {
      console.error('Failed to call timeout:', err);
    } finally {
      setLocalExecuting(false);
    }
  };
  const updateCoachAssist = async (settings) => {
    if (!gameId || !coachAvailable || coachBusyRef.current) return;
    coachBusyRef.current = true;
    setCoachBusy(true);
    setActionError(null);
    try {
      const res = await gameFetch(`${API_BASE}/api/game/coach-assist`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ game_id: gameId, ...settings }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Could not update Coach Assist.');
      if (data.game_state) updateGameState(data.game_state);
    } catch (err) {
      setActionError(err.message || 'Could not update Coach Assist.');
    } finally {
      coachBusyRef.current = false;
      setCoachBusy(false);
    }
  };

  const fourthDownOpponent = fourthDownOpponentLabel(homeTeam, awayTeam, humanIsHome);
  return (
    <div className="flex flex-col h-screen overflow-y-auto bg-gray-900">
      {(homeTeam?.season || awayTeam?.season) && <div className="text-gray-300 text-xs px-4 pt-2" role="note">
        Home: {homeTeam?.season} {homeTeam?.name} · Away: {awayTeam?.season} {awayTeam?.name} · Rules: {store.rulesSeason || store.currentSeason}
      </div>}
      <Scoreboard
        homeTeam={homeTeam}
        awayTeam={awayTeam}
        homeScore={homeScore}
        awayScore={awayScore}
        quarter={quarter}
        timeRemaining={timeRemaining}
        down={down}
        yardsToGo={yardsToGo}
        ballPosition={ballPosition}
        fieldPosition={fieldPosition}
        possession={possession}
        homeTimeouts={homeTimeouts}
        awayTimeouts={awayTimeouts}
        humanIsHome={humanIsHome}
        onCallTimeout={handleCallTimeout}
        canCallTimeout={!normalPlayBlocked && !localExecuting && !localShowPatChoice && !localShowPenaltyChoice && !localShowEndZoneChoice}
        isOvertime={isOvertime || false}
        otPeriod={otPeriod || 0}
        homeScoreFlash={homeScoreFlash}
        awayScoreFlash={awayScoreFlash}
      />

      {coachAvailable && !showBriefing && (
        <div className="flex flex-wrap items-center gap-2 px-4 pt-2 text-xs text-gray-300" data-testid="coach-bar">
          <button
            type="button"
            data-testid="coach-chip"
            aria-expanded={showBriefing}
            disabled={coachBusy}
            onClick={() => updateCoachAssist(coachAssist === 'off'
              ? { coach_assist: 'hints', coach_panel_hidden: false }
              : { coach_panel_hidden: false })}
            className="rounded-md border border-amber-500/60 bg-amber-500/10 px-3 py-1 font-semibold text-amber-300 hover:border-amber-300 disabled:opacity-50"
          >
            Coach: {coachAssist === 'off' ? 'Off' : coachAssist === 'full' ? 'Full' : 'Hints'}
            <span aria-hidden="true"> {coachAssist === 'off' ? '▸' : showBriefing ? '▴' : '▾'}</span>
          </button>
          {coachingOn && !showBriefing && clockTip && (
            <span role="note" data-testid="coach-clock-tip" className="text-amber-200">{clockTip}</span>
          )}
          {coachingOn && (
            <button
              type="button"
              disabled={coachBusy}
              onClick={() => updateCoachAssist({ coach_assist: 'off' })}
              className="rounded-md border border-gray-600 px-2 py-1 text-gray-300 hover:border-amber-400 disabled:opacity-50"
            >
              Turn off coach
            </button>
          )}
        </div>
      )}

      {untimedDownPending && (
        <div
          role="status"
          className="mx-4 mt-3 rounded-lg border-2 border-amber-300 bg-amber-900/80 px-4 py-3 text-center text-amber-50 shadow-lg"
        >
          <div className="font-bold uppercase tracking-wider">
            UNTIMED DOWN — Accepted foul at 0:00
          </div>
          <div className="text-sm text-amber-100">
            The quarter cannot end on an accepted defensive or offsetting foul. One untimed play remains.
          </div>
        </div>
      )}

      {twoMinuteWarningHalf && (
        <div
          role="status"
          className="mx-4 mt-3 rounded-lg border-2 border-sky-300 bg-sky-900/80 px-4 py-3 text-center text-sky-50 shadow-lg"
        >
          <div className="font-bold uppercase tracking-wider">
            TWO-MINUTE WARNING
          </div>
          <div className="text-sm text-sky-100">
            Official timeout — 2:00 remaining in the {twoMinuteWarningHalf} half
          </div>
        </div>
      )}

      <div className="flex-shrink-0 px-4 py-4">
        <FootballField 
          ballPosition={ballPosition} 
          possession={possession}
          quarter={pendingPat ? (pendingTryQuarter ?? quarter) : quarter}
          homeEndzoneColor={homeTeam?.team_color || '#8B0000'}
          awayEndzoneColor={awayTeam?.team_color || '#1E3A8A'}
          homeTeamName={homeTeam?.name || homeTeam?.abbreviation || 'HOME'}
          awayTeamName={awayTeam?.name || awayTeam?.abbreviation || 'AWAY'}
          yardsToGo={yardsToGo}
        />
      </div>

      {/* Fixed-height container for info panels - prevents layout shifts */}
      <div className="flex-shrink-0 min-h-[140px]">
        {/* Halftime Screen */}
        {showHalftime && (
          <Halftime
            homeTeam={homeTeam}
            awayTeam={awayTeam}
            homeScore={homeScore}
            awayScore={awayScore}
            quarter={quarter}
            onContinue={() => {
              halftimeAcknowledgedRef.current = true;
              setShowHalftime(false);
              setIsKickoff(true);
            }}
          />
        )}

        {showOvertime && !showHalftime && (
          <OvertimeAnnouncement
            homeTeam={homeTeam}
            awayTeam={awayTeam}
            humanIsHome={humanIsHome}
            rules={otRules}
            rulesSeason={store.rulesSeason || store.currentSeason}
            period={otPeriod}
            decisionType={otDecisionType}
            choiceTeam={otChoiceTeam}
            toss={otToss}
            onCall={handleOvertimeCall}
            onChoice={handleOvertimeChoice}
            onContinue={handleOvertimeContinue}
          />
        )}

        {/* Inline Kickoff Banner - More Prominent */}
        {isKickoff && !localExecuting && !localLastResult && !showHalftime && !showOvertime && !localShowEndZoneChoice && !localShowPenaltyChoice && (
          <div className="px-4 py-4 mx-4 mt-4 bg-gradient-to-r from-blue-800 to-blue-600 rounded-xl text-center shadow-lg border-2 border-blue-400">
            <div className="text-2xl font-bold text-white mb-3 uppercase tracking-wider">KICKOFF</div>
            <div className="text-lg text-blue-100 mb-4">
              {possession === 'home'
                ? `${homeTeam?.short_name || 'HOME'} kicks off to ${awayTeam?.short_name || 'AWAY'}`
                : `${awayTeam?.short_name || 'AWAY'} kicks off to ${homeTeam?.short_name || 'HOME'}`
              }
            </div>
            <button
              onClick={() => handleKickoff(false)}
              className="px-10 py-4 bg-white text-blue-700 rounded-lg font-bold text-xl hover:bg-blue-100 transition-all shadow-md"
            >
              KICK OFF
            </button>
            {playerOffense && kickoffOnsideEligible && (
              <button
                onClick={() => handleKickoff(true)}
                className="ml-3 px-8 py-4 bg-red-600 text-white rounded-lg font-bold text-xl hover:bg-red-700 transition-all shadow-md"
              >
                ONSIDE KICK
              </button>
            )}
            {playerOffense && !kickoffOnsideEligible && kickoffOnsideReason && (
              <div className="text-sm text-blue-100 mt-3">{kickoffOnsideReason}</div>
            )}
          </div>
        )}

        {/* Dice Display - always reserve space */}
        <div className="px-4 pb-2 min-h-[80px] flex items-center justify-center">
          {(localIsRolling || localDiceResult) ? (
            <DiceDisplay
              offenseRoll={localDiceResult?.offenseRoll}
              defenseRoll={localDiceResult?.defenseRoll}
              result={localDiceResult?.result}
              isRolling={localIsRolling}
              onAnimationComplete={() => { setIsKickPlay(false); }}
              hideDefenseDice={isKickPlay}
            />
          ) : (
            <div className="h-[80px] flex items-center justify-center text-gray-500 text-sm">
              {/* Placeholder to reserve space */}
            </div>
          )}
        </div>

        {/* CPU Decision Panel */}
        {showCpuDecision && cpuFourthDownDecision && !localShowEndZoneChoice
          && !overtimeDecisionPending && !showOvertime && (
          <div className="px-4 pb-2">
            <CpuDecisionPanel 
              decision={cpuFourthDownDecision} 
              opponentName={fourthDownOpponent}
              onExecute={handleCpuDecisionExecute} 
              onCancel={() => {
                clearCpuFourthDownDecision();
                clearPendingDefensePlay();
              }}
            />
          </div>
        )}

        {pendingCpuFourthDown && !showCpuDecision && !localShowEndZoneChoice
          && !overtimeDecisionPending && !showOvertime && (
          <div className="px-4 pb-2">
            <CpuDecisionPanel 
              decision={pendingCpuFourthDown} 
              opponentName={fourthDownOpponent}
              onExecute={handleCpuFourthDownExecute} 
              onCancel={() => {
                clearPendingCpuFourthDown();
              }}
            />
          </div>
        )}

        {/* Field Goal Warning Panel */}
        {showFieldGoalWarning && fieldGoalAdvice?.warning && !localShowEndZoneChoice && (
          <div className="px-4 pb-2">
            <FieldGoalWarningPanel
              advice={fieldGoalAdvice}
              onConfirm={handleFieldGoalConfirm}
              onCancel={() => setShowFieldGoalWarning(false)}
            />
          </div>
        )}

        {/* Punt Options Panel */}
        {showPuntOptions && !localShowEndZoneChoice && (
          <div className="px-4 pb-2">
            <PuntOptionsPanel 
              ballPosition={ballPosition}
              onSelect={handlePuntOptions}
              onCancel={() => {
                setShowPuntOptions(false);
                setPendingPuntPlay(null);
              }}
            />
          </div>
        )}

        {/* PAT Choice Panel */}
        {localShowPatChoice && !localShowEndZoneChoice && !localShowPenaltyChoice && (
          <div className="px-4 pb-2">
            <PATChoicePanel 
              canGoForTwo={canGoForTwo}
              cpuShouldGoForTwo={cpuShouldGoForTwo}
              scoringTeamIsPlayer={scoringTeamIsPlayer}
              disabled={localExecuting}
              onPatKick={handlePatKick}
              onPatTwoPoint={handlePatTwoPoint}
              onCpuPat={handleCpuPat}
              onCpuTwoPoint={handleCpuTwoPoint}
            />
          </div>
        )}

        {/* PAT Result */}
        {localPatResult && (
          <div className="px-4 pb-2">
            <div className={`rounded-lg px-4 py-4 text-center ${localPatResult.success ? 'bg-green-700' : 'bg-red-700'}`}>
              <div className="text-xl font-bold text-white">
                {localPatResult.type === 'two_point' ? 'TWO-POINT CONVERSION' : 'EXTRA POINT'}
              </div>
              <div className="text-2xl font-bold text-white mt-2">
                {localPatResult.success ? 'GOOD!' : 'NO GOOD!'}
              </div>
              <div className="text-white mt-1">{localPatResult.description}</div>
            </div>
          </div>
        )}

        {/* Penalty Decision Panel */}
        {localShowPenaltyChoice && localPendingPenaltyData && !localShowEndZoneChoice && (
          <div className="px-4 pb-2">
            {/* The API resolves CPU penalties before returning a pending human choice. */}
            <PenaltyDecisionPanel 
              penaltyData={localPendingPenaltyData} 
              onDecision={handlePenaltyDecision}
              cpuIsOnDefense={false}
            />
          </div>
        )}

        {/* End-Zone Interception Return Panel */}
        {localShowEndZoneChoice && localPendingEndZoneData && (
          <div className="px-4 pb-2">
            <EndZoneInterceptionPanel
              endZoneData={localPendingEndZoneData}
              onDecision={handleEndZoneInterceptionDecision}
              disabled={localExecuting}
            />
          </div>
        )}
      </div>

      {showBriefing && (
        <CoachBriefing
          briefing={coachBriefing}
          coachAssist={coachAssist}
          busy={coachBusy}
          onClose={() => updateCoachAssist({ coach_panel_hidden: true })}
          onModeChange={mode => updateCoachAssist({ coach_assist: mode })}
          onOpenScouting={() => setShowScouting(true)}
        />
      )}

      <GamePlayArea plays={playLog} modifiers={
        <PlayModifiers
          selectedPlay={humanPlaySelected}
          disabled={!gameId || localExecuting || isKickoff || pendingPat || gameOver ||
            halftimePending || showHalftime || showPuntOptions || showFieldGoalWarning || localShowPatChoice || localShowPenaltyChoice || localShowEndZoneChoice}
        />
      }>
          {playerOffense ? (
            <>
              {down === 4 && fieldGoalAdvice?.show_percentage && fieldGoalAdvice.make_percent_label && (
                <div
                  data-testid="field-goal-hint"
                  className="mb-2 rounded border border-amber-500/50 bg-gray-900 px-3 py-1.5 text-xs text-amber-200"
                >
                  FG {fieldGoalAdvice.statistical_distance} yd —{' '}
                  <strong>{fieldGoalAdvice.make_percent_label}</strong> chart make
                </div>
              )}
              <OffensePlays
                selectedPlay={humanPlaySelected}
                onSelectPlay={handleOffensePlay}
                defaultPlay={activeDefaultPlay}
                coachSuggestions={activeCoachSuggestions}
                isHumanTurn={true}
                disabled={normalPlayBlocked || localExecuting || showPuntOptions || showFieldGoalWarning || localShowPenaltyChoice || localShowEndZoneChoice}
              />
            </>
          ) : (
            <div>
              {cpuGoingForIt && (
                <div className="mb-2 px-4 py-2 bg-yellow-600 rounded text-white font-bold text-center animate-pulse">
                  {fourthDownOpponent
                    ? `${fourthDownOpponent} are going for it on 4th down`
                    : 'CPU IS GOING FOR IT!'}
                </div>
              )}
              <DefensePlays
                selectedPlay={humanPlaySelected}
                onSelectPlay={handleDefensePlay}
                defaultPlay={activeDefaultPlay}
                isHumanTurn={true}
                disabled={normalPlayBlocked || localExecuting || localShowPenaltyChoice || localShowEndZoneChoice}
              />
            </div>
          )}
      </GamePlayArea>

      {/* Final result acknowledgment or CONTINUE button for special plays */}
      {localLastResult && !localExecuting && !localIsRolling && !localShowPatChoice && !localShowPenaltyChoice && !localShowEndZoneChoice && (
        (() => {
          const result = localLastResult;
          const isFinalResult = gameOver && !pendingPat;
          const isSpecial = result?.turnover || result?.touchdown || result?.safety || result?.pending_penalty_decision;
          return (isFinalResult || isSpecial) ? (
            <div className="px-4 pb-2">
              <button
                onClick={() => {
                  setLocalLastResult(null);
                  setLocalDiceResult(null);
                  setHumanPlay(null);
                  if (isFinalResult) setGamePhase('gameOver');
                }}
                className="w-full py-3 bg-green-600 text-white rounded-lg font-bold text-lg hover:bg-green-700"
              >
                {isFinalResult ? 'VIEW FINAL SCORE' : 'CONTINUE'}
              </button>
            </div>
          ) : null;
        })()
      )}

      {actionError && <p role="alert" className="rounded-lg bg-red-900 px-4 py-3 text-white">{actionError}{pendingPat && !playerOffense && <button className="ml-4 underline" onClick={() => {
        if (cpuPatInFlightRef.current || sessionPersistence.getFailure()) return;
        cpuPatInFlightRef.current = true;
        void handleCpuPatAuto(gameId);
      }}>Retry automatic try</button>}</p>}
      {/* Bottom Controls */}
      {saveFeedback && (
        <p role={saveFeedback.error ? 'alert' : 'status'} className="fixed bottom-4 left-1/2 -translate-x-1/2 z-50 max-w-[90vw] rounded-lg border border-gray-400 bg-gray-800 px-4 py-3 text-sm text-white shadow-lg pointer-events-none">
          {saveFeedback.message}
        </p>
      )}
      <div className="px-4 pb-4 flex flex-wrap gap-2 justify-between items-center">
        <button
          onClick={handleReturnToMenu}
          className="px-4 py-2 bg-gray-700 text-white rounded-lg hover:bg-gray-600"
        >
          EXIT
        </button>
        <div className="flex flex-wrap gap-2">
          <ChartViewer
            gameId={gameId}
            homeTeam={homeTeam}
            awayTeam={awayTeam}
            initialSide={humanIsHome ? 'home' : 'away'}
            initialChart={playerOffense ? 'offense' : 'defense'}
          />
          <button
            onClick={handleSaveReplay}
            disabled={browserMode || isKickoff || pendingPat || pendingPenaltyData || localShowEndZoneChoice}
            className="px-4 py-2 bg-purple-700 text-white rounded-lg hover:bg-purple-600 text-sm disabled:opacity-50 disabled:cursor-not-allowed"
          >
            SAVE REPLAY
          </button>
          <button
            onClick={handleSaveGame}
            disabled={localExecuting || localShowEndZoneChoice}
            className="px-4 py-2 bg-blue-700 text-white rounded-lg hover:bg-blue-600 disabled:opacity-50 disabled:cursor-not-allowed"
          >
            SAVE GAME
          </button>
        </div>
      </div>

      <ScoutingDrawer
        open={showScouting}
        onClose={() => setShowScouting(false)}
        homeTeam={homeTeam}
        awayTeam={awayTeam}
        humanIsHome={humanIsHome}
        briefing={coachBriefing}
      />
    </div>
  );
};

export default PlayingPhase;
