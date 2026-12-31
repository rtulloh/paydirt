import { expect,it } from 'vitest';
import { useGameStore } from './gameStore';
it('uses canonical live history without duplicating component display entries',()=>{
 useGameStore.getState().reset();
 const history=[{description:'Engine kickoff',possession:'away',possessionSemantics:'preplay'}];
 useGameStore.getState().updateGameState({play_history:history});
 useGameStore.getState().addToPlayLog({description:'Duplicate component kickoff'});
 expect(useGameStore.getState().playLog).toEqual(history);
 useGameStore.getState().restoreSession({game_id:'restored',game_state:{play_history:history},play_history:history});
 expect(useGameStore.getState().playLog).toEqual(history);
});
it('retains component append compatibility without canonical history',()=>{
 useGameStore.getState().reset();useGameStore.getState().addToPlayLog({description:'Legacy'});
 expect(useGameStore.getState().playLog).toEqual([{description:'Legacy'}]);
});
it('restores a pending coin toss instead of prematurely opening play',()=>{useGameStore.getState().restoreSession({game_id:'new',game_state:{game_over:false,home_team:{},away_team:{}},play_history:[]},{phase:'coinToss'});expect(useGameStore.getState().gamePhase).toBe('coinToss')});
it('displays completed games as finals and resets stale UI selections',()=>{useGameStore.setState({pendingDefensePlay:'BLITZ',selectedModifier:'S'});useGameStore.getState().restoreSession({game_id:'new',game_state:{game_over:true,home_team:{},away_team:{}},play_history:[{description:'Final'}]});expect(useGameStore.getState()).toMatchObject({gamePhase:'gameOver',pendingDefensePlay:null,selectedModifier:null,playLog:[{description:'Final'}]})});

it('keeps governing rules separate from each chart year',()=>{useGameStore.getState().restoreSession({game_id:'mixed',game_state:{home_team:{season:'2026'},away_team:{season:'2025'},rules_season:'2024'}});expect(useGameStore.getState().rulesSeason).toBe('2024');expect(useGameStore.getState().homeTeam.season).toBe('2026')});

it.each([{pending_penalty_decision:true,penalty_choice:{description:'Choose foul'}},{pending_end_zone_interception_return_decision:true,int_catch_depth:4}])('restores authoritative pending choice before terminal phase',pending=>{useGameStore.getState().restoreSession({game_id:'pending',game_state:{game_over:true,halftime_pending:true},pending_result:pending});expect(useGameStore.getState()).toMatchObject({gamePhase:'playing',restoredPendingResult:pending})});
it('clears pending choice on a different restore',()=>{useGameStore.setState({restoredPendingResult:{pending_penalty_decision:true}});useGameStore.getState().restoreSession({game_id:'plain',game_state:{}});expect(useGameStore.getState().restoredPendingResult).toBeNull()});

it('keeps an expired regulation touchdown in play until its owed try resolves',()=>{useGameStore.getState().restoreSession({game_id:'owed',game_state:{game_over:true,pending_pat:true}});expect(useGameStore.getState()).toMatchObject({gamePhase:'playing',gameOver:true,pendingPat:true})});
it('restores the pending try scoring quarter and clears it with the try',()=>{useGameStore.getState().restoreSession({game_id:'try',game_state:{quarter:4,pending_pat:true,pending_try_quarter:3}});expect(useGameStore.getState()).toMatchObject({quarter:4,pendingPat:true,pendingTryQuarter:3});useGameStore.getState().updateGameState({quarter:4,pending_pat:false,pending_try_quarter:null});expect(useGameStore.getState()).toMatchObject({quarter:4,pendingPat:false,pendingTryQuarter:null})});

it('restores the overtime toss, its winner and the home-governed rules',()=>{
 useGameStore.getState().restoreSession({game_id:'ot',game_state:{
  is_overtime:true,ot_period:1,overtime_pending:true,is_kickoff:false,
  ot_coin_toss_pending:true,ot_coin_toss_winner:null,rules_season:'2025',
  ot_rules:{format:'both_possession',period_length_minutes:10,coin_toss_winner_receives:true},
 }});
 expect(useGameStore.getState()).toMatchObject({
  isOvertime:true,otPeriod:1,overtimePending:true,otCoinTossPending:true,otCoinTossWinner:null,
  otRules:{format:'both_possession',period_length_minutes:10,coin_toss_winner_receives:true},
 });
});
it('restores a later overtime decision type and choice team',()=>{
 useGameStore.getState().restoreSession({game_id:'ot3',game_state:{
  is_overtime:true,ot_period:3,overtime_pending:false,ot_coin_toss_pending:true,
  ot_decision_type:'choice',ot_choice_team:'home',rules_season:'2026',
 }});
 expect(useGameStore.getState()).toMatchObject({
  isOvertime:true,otPeriod:3,otCoinTossPending:true,otDecisionType:'choice',otChoiceTeam:'home',
 });
});
it('clears the overtime toss once it is resolved',()=>{
 useGameStore.setState({otCoinTossPending:true,otCoinTossWinner:null});
 useGameStore.getState().updateGameState({is_overtime:true,ot_coin_toss_pending:false,ot_coin_toss_winner:'home'});
 expect(useGameStore.getState()).toMatchObject({otCoinTossPending:false,otCoinTossWinner:'home'});
});

it('accepts a component entry after an authoritative response without history',()=>{
 useGameStore.getState().reset();
 useGameStore.getState().updateGameState({play_history:[{description:'Engine kickoff'}]});
 useGameStore.getState().updateGameState({quarter:5,time_remaining:600});
 useGameStore.getState().addToPlayLog({description:'OT coin toss'});
 expect(useGameStore.getState().playLog).toEqual([
  {description:'Engine kickoff'},{description:'OT coin toss'},
 ]);
});

it('retains engine box-score stats across updates and clears them on reset',()=>{
 useGameStore.getState().reset();
 const home_stats={total_yards:342,rushing_yards:131};
 const away_stats={total_yards:280,rushing_yards:90};
 useGameStore.getState().updateGameState({home_stats,away_stats});
 useGameStore.getState().updateGameState({quarter:4,time_remaining:0});
 expect(useGameStore.getState()).toMatchObject({homeStats:home_stats,awayStats:away_stats});
 useGameStore.getState().reset();
 expect(useGameStore.getState()).toMatchObject({homeStats:null,awayStats:null});
});
it('restores final box-score stats from a saved game',()=>{
 const home_stats={total_yards:342};
 useGameStore.getState().restoreSession({game_id:'box',game_state:{game_over:true,home_team:{},away_team:{},home_stats,away_stats:{total_yards:280}}});
 expect(useGameStore.getState()).toMatchObject({homeStats:home_stats,awayStats:{total_yards:280}});
});


it('exposes the engine untimed-down flag and clears it after the extra play',()=>{
 useGameStore.getState().reset();
 useGameStore.getState().restoreSession({game_id:'untimed',game_state:{time_remaining:0,untimed_down_pending:true}});
 expect(useGameStore.getState().untimedDownPending).toBe(true);
 useGameStore.getState().updateGameState({time_remaining:0,untimed_down_pending:true});
 expect(useGameStore.getState().untimedDownPending).toBe(true);
 useGameStore.getState().updateGameState({quarter:3,time_remaining:900,untimed_down_pending:false});
 expect(useGameStore.getState().untimedDownPending).toBe(false);
});
