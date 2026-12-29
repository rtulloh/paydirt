import { gameFetch } from '../../runtime/gameFetch';
import React, { useState, useEffect } from 'react';
import { useGameStore } from '../../store/gameStore';
import { API_BASE } from '../../config';
import MatchupBuilder from './MatchupBuilder';
import TeamIdentityCard from './TeamIdentityCard';

const TeamSelectPhase = ({ onTeamSelected, onBackToMenu }) => {
  const [seasons, setSeasons] = useState([]);
  const [catalog, setCatalog] = useState([]);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [loadError, setLoadError] = useState(null);
  const [retry, setRetry] = useState(0);
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState('');
  const [playerTeam, setPlayerTeam] = useState(null);
  const [opponentTeam, setOpponentTeam] = useState(null);
  const [playerSeason, setPlayerSeason] = useState(null);
  const [opponentSeason, setOpponentSeason] = useState(null);
  const [playerIsHome, setPlayerIsHome] = useState(true);
  const [difficulty, setDifficulty] = useState('medium');
  const [coachAssistOverride, setCoachAssistOverride] = useState(null);
  const coachAssist = coachAssistOverride ?? (difficulty === 'easy' ? 'hints' : 'off');

  const { setGameId, updateGameState, setIsKickoff, setCurrentSeason } = useGameStore.getState();

  useEffect(() => {
    let active = true;
    setCatalogLoading(true);
    setLoadError(null);
    gameFetch(`${API_BASE}/api/seasons`)
      .then(res => {
        if (!res.ok) throw new Error('Could not load seasons.');
        return res.json();
      })
      .then(async data => {
        if (!active) return;
        const available = data.seasons || [];
        setSeasons(available);
        if (!available.length) {
          setCatalog([]);
          setCatalogLoading(false);
          return;
        }
        const responses = await Promise.all(available.map(season =>
          gameFetch(`${API_BASE}/api/teams?season=${encodeURIComponent(season)}`)
            .then(res => res.ok ? res.json() : Promise.reject(new Error(`Could not load ${season} teams.`)))
            .then(body => (body.teams || []).map(team => ({ ...team, season, id: `${season}/${team.id}` })))
        ));
        if (!active) return;
        const editions = responses.flat();
        const byId = new Map(editions.map(team => [team.id, team]));
        const carry = (slug, toSeason) => editions.find(team =>
          String(team.season) === String(toSeason) && String(team.id).split('/')[1] === slug
        );
        const homeEdition = byId.get(playerTeam?.id);
        const awayEdition = byId.get(opponentTeam?.id);
        const firstSeason = available[0];
        const defaultHome =
          carry(String(homeEdition?.id || '').split('/')[1], firstSeason) ||
          editions.find(team => String(team.season) === String(firstSeason)) ||
          null;
        const defaultAway =
          carry(String(awayEdition?.id || '').split('/')[1] || String(defaultHome?.id || '').split('/')[1], firstSeason);
        const away = defaultAway && defaultAway.id !== defaultHome?.id
          ? defaultAway
          : editions.find(team =>
            String(team.season) === String(firstSeason) && team.id !== defaultHome?.id
          ) || null;
        setCatalog(editions);
        setPlayerSeason(available[0]);
        setOpponentSeason(available[0]);
        setPlayerTeam(defaultHome || null);
        setOpponentTeam(away);
        setCatalogLoading(false);
      })
      .catch(() => {
        if (!active) return;
        setLoadError('Could not load the team catalog. Please retry.');
        setCatalogLoading(false);
      });
    return () => { active = false; };
  }, [retry]);

  const currentTeam = (id) => catalog.find(team => team.id === id) || null;

  const changeSide = (side, change) => {
    setStartError('');
    if (side === 'home') {
      setPlayerSeason(change.season);
      setPlayerTeam(currentTeam(change.teamId));
      if (change.teamId && change.teamId === opponentTeam?.id) setOpponentTeam(null);
    } else {
      setOpponentSeason(change.season);
      setOpponentTeam(currentTeam(change.teamId));
      if (change.teamId && change.teamId === playerTeam?.id) setPlayerTeam(null);
    }
  };

  const swapTeams = () => {
    setStartError('');
    const homeTeam = playerTeam;
    const homeSeason = playerSeason;
    setPlayerTeam(opponentTeam);
    setOpponentTeam(homeTeam);
    setPlayerSeason(opponentSeason);
    setOpponentSeason(homeSeason);
  };

  const useSameSeason = () => {
    if (!playerSeason) return;
    setOpponentSeason(playerSeason);
    if (!opponentTeam || String(opponentTeam.season || '') !== String(playerSeason)) {
      setOpponentTeam(null);
    }
  };

  const canStart = !catalogLoading && !loadError && !starting && playerTeam && opponentTeam
    && playerTeam.id !== opponentTeam.id;
  const profilesAvailable = Boolean(playerTeam?.tendencies || opponentTeam?.tendencies);
  // The cards name the HOME and AWAY seats. The human control side is a
  // separate choice, so the submitted player identity depends on playerIsHome.
  const homeSelection = { team: playerTeam, season: playerSeason };
  const awaySelection = { team: opponentTeam, season: opponentSeason };
  const playerSelection = playerIsHome ? homeSelection : awaySelection;
  const cpuSelection = playerIsHome ? awaySelection : homeSelection;
  // The engine takes its rules from the home chart directory.
  const rulesSeason = homeSelection.season;

  const handleStartGame = () => {
    if (!canStart) return;
    setStarting(true);
    setStartError('');

    gameFetch(`${API_BASE}/api/game/new`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        player_team: playerSelection.team.id,
        season: rulesSeason,
        player_season: playerSelection.season,
        opponent_season: cpuSelection.season,
        play_as_home: playerIsHome,
        opponent_team: cpuSelection.team.id,
        difficulty,
        coach_assist: profilesAvailable ? coachAssist : 'off',
        player_end_zone_interception_policy: 'ask',
        opponent_end_zone_interception_policy: 'auto',
        player_attempt_end_zone_interception_returns: false,
      })
    })
      .then(async res => {
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Could not start this game.');
        return data;
      })
      .then(data => {
        setGameId(data.game_id);
        updateGameState(data.game_state);
        setIsKickoff(true);
        setCurrentSeason(rulesSeason);
        onTeamSelected?.({
          playerTeam: playerSelection.team,
          opponentTeam: cpuSelection.team,
          playerIsHome,
          playerSeason: playerSelection.season,
          opponentSeason: cpuSelection.season,
        });
      })
      .catch(err => {
        setStartError(err.message || 'Could not start this game. Please retry.');
        setStarting(false);
      });
  };

  if (catalogLoading) {
    return (
      <div className="min-h-screen bg-gray-900 flex items-center justify-center">
        <div role="status" className="text-white text-xl">Loading teams...</div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-gray-900">
      <div className="max-w-5xl mx-auto px-4 py-8">
        <div className="text-center mb-6">
          <h1 className="text-3xl font-bold text-white mb-2">SELECT TEAMS</h1>
          <p className="text-gray-400">Choose a home and away team. Each side can use a different chart year.</p>
        </div>

        {loadError && (
          <div role="alert" className="text-center text-red-300 mb-4">
            <p>{loadError}</p>
            <button className="mt-2 px-4 py-2 bg-gray-700 rounded-lg text-white" onClick={() => setRetry(value => value + 1)}>Retry</button>
          </div>
        )}

        {!loadError && seasons.length === 0 && (
          <p className="text-center text-gray-300">No teams available for this season.</p>
        )}

        {!loadError && seasons.length > 0 && (
          <MatchupBuilder
            seasons={seasons}
            teams={catalog}
            home={{ season: playerSeason, teamId: playerTeam?.id || '' }}
            away={{ season: opponentSeason, teamId: opponentTeam?.id || '' }}
            onHomeChange={change => changeSide('home', change)}
            onAwayChange={change => changeSide('away', change)}
            onSwap={swapTeams}
            onUseSameSeason={useSameSeason}
            disabled={starting}
          >
            {playerTeam && opponentTeam && (
              <div className="rounded-lg bg-gray-800 p-4 space-y-4">
                <div className="flex flex-wrap items-center justify-center gap-4">
                  <span className="font-bold text-gray-300">PLAY AS:</span>
                  <div className="flex gap-2">
                    <button
                      onClick={() => setPlayerIsHome(true)}
                      className={`px-4 py-2 rounded-lg font-medium transition-all ${playerIsHome ? 'bg-blue-600 text-white' : 'bg-gray-700 text-gray-300 hover:bg-gray-600'}`}
                    >HOME</button>
                    <button
                      onClick={() => setPlayerIsHome(false)}
                      className={`px-4 py-2 rounded-lg font-medium transition-all ${!playerIsHome ? 'bg-blue-600 text-white' : 'bg-gray-700 text-gray-300 hover:bg-gray-600'}`}
                    >AWAY</button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-center gap-4">
                  <span className="font-bold text-gray-300">DIFFICULTY:</span>
                  <div className="flex gap-2">
                    {['easy', 'medium', 'hard'].map((diff) => (
                      <button
                        key={diff}
                        onClick={() => setDifficulty(diff)}
                        className={`px-4 py-2 rounded-lg font-medium transition-all capitalize ${difficulty === diff ? 'bg-purple-600 text-white' : 'bg-gray-700 text-gray-300 hover:bg-gray-600'}`}
                      >{diff}</button>
                    ))}
                  </div>
                </div>
                {profilesAvailable && (
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center justify-center gap-4">
                      <span className="font-bold text-gray-300">COACH ASSIST:</span>
                      <div className="flex gap-2" role="group" aria-label="Coach Assist">
                        {[['off', 'Off'], ['hints', 'Hints'], ['full', 'Full']].map(([value, label]) => (
                          <button
                            key={value}
                            type="button"
                            aria-pressed={coachAssist === value}
                            onClick={() => setCoachAssistOverride(value)}
                            className={`px-4 py-2 rounded-lg font-medium transition-all ${coachAssist === value ? 'bg-amber-500 text-gray-950' : 'bg-gray-700 text-gray-300 hover:bg-gray-600'}`}
                          >{label}</button>
                        ))}
                      </div>
                    </div>
                    <p className="text-center text-xs text-gray-400">Human guidance only; difficulty still controls CPU strength.</p>
                  </div>
                )}
                {profilesAvailable && (
                  <div className="grid gap-3 md:grid-cols-2" data-testid="matchup-identities">
                    <TeamIdentityCard team={playerTeam} role="Home seat" testId="identity-card-home" />
                    <TeamIdentityCard team={opponentTeam} role="Away seat" testId="identity-card-away" />
                  </div>
                )}
              </div>
            )}
          </MatchupBuilder>
        )}

        {startError && <p role="alert" className="text-red-300 text-center mb-4">{startError}</p>}
        <div className="text-center">
          <button
            onClick={handleStartGame}
            disabled={!canStart}
            className={`px-8 py-4 rounded-lg font-bold text-xl transition-all ${canStart ? 'bg-green-600 text-white hover:bg-green-700' : 'bg-gray-600 text-gray-400 cursor-not-allowed'}`}
          >
            {starting ? 'STARTING GAME…' : canStart ? 'START GAME' : 'SELECT BOTH TEAMS'}
          </button>
        </div>

        <div className="mt-6 text-center">
          <button onClick={onBackToMenu} className="text-gray-400 hover:text-white transition-colors">Back to Menu</button>
        </div>
      </div>
    </div>
  );
};

export default TeamSelectPhase;
