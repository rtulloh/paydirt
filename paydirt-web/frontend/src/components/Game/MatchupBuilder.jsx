import React, { useMemo, useState } from 'react';
import TeamPicker from './TeamPicker';

const slugOf = (editionId) => (editionId ? String(editionId).split('/')[1] : '');

const teamsInSeason = (teams, season) =>
  teams.filter((team) => String(team.season) === String(season));

/**
 * Two-sided matchup builder modelled on Bowl Bound's MatchupBuilder.
 *
 * Both sides are visible at once, each with its own season scope and searchable
 * team picker. Changing a season tries to carry the same franchise across;
 * otherwise the side's team is cleared with an explicit notice.
 */
export default function MatchupBuilder({
  seasons,
  teams,
  home,
  away,
  onHomeChange,
  onAwayChange,
  onSwap,
  onUseSameSeason,
  disabled = false,
  rulesError,
  onRetryRules,
  children,
}) {
  const [notice, setNotice] = useState({ home: '', away: '' });
  const byId = useMemo(() => new Map(teams.map((team) => [team.id, team])), [teams]);
  const sameSeason = Boolean(home.season && away.season && home.season === away.season);

  const raise = (side, message) =>
    setNotice((current) => ({ ...current, [side]: message }));

  const changeSeason = (side, season) => {
    const current = side === 'home' ? home : away;
    const slug = slugOf(current.teamId);
    const carried = teamsInSeason(teams, season).find((team) => slugOf(team.id) === slug);
    const change = side === 'home' ? onHomeChange : onAwayChange;
    change({ season, teamId: carried ? carried.id : '' });
    raise(side, carried || !current.teamId ? '' : `Choose a ${season} team for this side.`);
  };

  const changeTeam = (side, team) => {
    const current = side === 'home' ? home : away;
    const change = side === 'home' ? onHomeChange : onAwayChange;
    change({ season: team ? String(team.season) : current.season, teamId: team ? team.id : '' });
    raise(side, '');
  };

  const side = (name) => {
    const value = name === 'home' ? home : away;
    return (
      <fieldset
        className="rounded-lg border border-gray-700 bg-gray-800/60 p-4"
        data-testid={`${name}-card`}
      >
        <legend className="px-2 font-bold uppercase text-white">
          {name === 'home' ? 'Home' : 'Away'}
        </legend>
        <div className="space-y-3">
          <label className="block text-gray-300">
            Season
            <select
              className="block w-full bg-gray-800 rounded-lg p-3 mt-1 text-white"
              value={value.season || ''}
              onChange={(event) => changeSeason(name, event.target.value)}
              disabled={disabled}
              data-testid={`${name}-season`}
            >
              {!value.season && <option value="">Choose a season</option>}
              {(seasons || []).map((season) => (
                <option key={season} value={season}>
                  {season} ({teamsInSeason(teams, season).length} teams)
                </option>
              ))}
            </select>
          </label>
          {value.season && (
            <TeamPicker
              label={name === 'home' ? 'Home team' : 'Away team'}
              teams={teams}
              season={value.season}
              value={value.teamId}
              onSelect={(team) => changeTeam(name, team)}
              disabled={disabled}
              testId={`${name}-select`}
            />
          )}
          {notice[name] && (
            <p className="text-sm text-yellow-200" role="status">{notice[name]}</p>
          )}
        </div>
      </fieldset>
    );
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-[1fr_auto_1fr] sm:items-start">
        {side('home')}
        <button
          type="button"
          className="self-center rounded-lg border border-gray-600 px-4 py-2 text-white hover:bg-gray-700 sm:mt-10"
          onClick={() => { onSwap(); setNotice({ home: '', away: '' }); }}
          disabled={disabled}
          data-testid="swap-sides"
          aria-label="Swap home and away"
        >
          ⇄
        </button>
        {side('away')}
      </div>
      {!sameSeason && home.season && (
        <button
          type="button"
          className="text-sm underline text-gray-300"
          onClick={() => { onUseSameSeason(); raise('away', ''); }}
          disabled={disabled}
          data-testid="same-season"
        >
          Use {home.season} for both teams
        </button>
      )}
      {rulesError && (
        <div className="rounded-lg border border-red-700 bg-red-950/40 p-3 text-sm" role="alert">
          <p>{rulesError}</p>
          {onRetryRules && (
            <button type="button" className="mt-2 underline" onClick={onRetryRules}>Retry rules</button>
          )}
        </div>
      )}
      {home.season && (
        <section
          className="rounded-lg border border-green-700 bg-green-950/40 p-3 text-sm text-green-100"
          aria-live="polite"
          data-testid="rules-banner"
        >
          <p className="font-bold">Playing under {home.season} rules</p>
          <p className="mt-1">The home team's chart year governs kickoff placement, touchbacks, timing and overtime. Each side keeps its own charts and roster.</p>
        </section>
      )}
      {children}
    </div>
  );
}
