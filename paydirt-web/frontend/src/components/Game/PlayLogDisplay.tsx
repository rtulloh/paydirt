import { useRef, useEffect } from 'react';
import { derivePlayLogDisplayTeams } from '../../utils/gameFlowLogic';

interface PlayLogEntry {
  quarter?: number;
  timeRemaining?: number;
  down?: number;
  yardsToGo?: number;
  ballPosition?: number;
  lineOfScrimmage?: number;
  fieldPosition?: string;  // Pre-calculated by backend
  newFieldPosition?: string;  // Post-play position pre-calculated by backend
  offenseTeam?: string;
  defenseTeam?: string;
  homeTeamAbbrev?: string;
  awayTeamAbbrev?: string;
  playerTeam?: string;
  offensePlay?: string;
  defensePlay?: string;
  offenseCall?: string;
  defenseCall?: string;
  description?: string;
  narrative?: string;
  trace?: string;
  commentary?: string;
  ruleExplanation?: string;
  headline?: string;
  yards?: number;
  newPosition?: number;
  scoreChange?: string;
  turnover?: boolean;
  humanIsHome?: boolean;
  possession?: 'home' | 'away';
  // 'preplay' marks entries written by the possession-aware format. Older
  // entries can hold post-play possession, so they must not be reinterpreted.
  possessionSemantics?: 'preplay';
}

// Fixed fallback for saved entries created before the backend stored canonical
// call labels. New entries always carry offenseCall/defenseCall from the engine.
const LEGACY_OFFENSE_CALL_NAMES: Record<string, string> = {
  '1': 'Line Plunge',
  '2': 'Off Tackle',
  '3': 'End Run',
  '4': 'Draw',
  '5': 'Screen',
  '6': 'Short Pass',
  '7': 'Medium Pass',
  '8': 'Long Pass',
  '9': 'TE Short/Long',
  Q: 'QB Sneak',
  K: 'QB Kneel',
  P: 'Punt',
  F: 'Field Goal',
  S: 'Spike',
  H: 'Hail Mary',
  KO: 'Kickoff',
  XP: 'Extra Point',
  '2PT': 'Two Point',
};

const LEGACY_DEFENSE_CALL_NAMES: Record<string, string> = {
  A: 'Standard (A)',
  B: 'Short Yardage (B)',
  C: 'Spread (C)',
  D: 'Short Pass (D)',
  E: 'Long Pass (E)',
  F: 'Blitz (F)',
  KR: 'Kick Return',
};

function legacyCallName(code: string | undefined, names: Record<string, string>): string {
  if (!code) return '';
  return names[code.trim().toUpperCase()] || code;
}

function formatFieldPosition(pos: number | undefined, possession: 'home' | 'away' | undefined, homeAbbrev: string, awayAbbrev: string, humanIsHome: boolean | undefined): string {
  if (pos === undefined || pos === null) return '';
  
  const hasBall = possession === 'home';
  
  if (hasBall) {
    // Home team has the ball
    if (pos <= 50) {
      return `${homeAbbrev} ${pos}`;
    } else {
      return `${homeAbbrev} ${100 - pos}`;
    }
  } else {
    // Away team has the ball
    if (pos <= 50) {
      // Ball on home side - away team at opponent's yard line
      return `${awayAbbrev} ${100 - pos}`;
    } else {
      // Ball on away side - away team at their own yard line
      return `${awayAbbrev} ${pos}`;
    }
  }
}

interface PlayLogDisplayProps {
  plays?: PlayLogEntry[];
  onPlayClick?: (play: PlayLogEntry) => void;
  showHeading?: boolean;
}

// Overtime periods are engine quarters 5, 6, ...; label them OT1, OT2, ...
function formatPeriod(quarter: number | undefined): string {
  if (quarter === undefined || !Number.isFinite(quarter)) return 'Q?';
  return quarter > 4 ? `OT${quarter - 4}` : `Q${quarter}`;
}

function formatClock(seconds: number | undefined): string {
  if (seconds === undefined || !Number.isFinite(seconds)) return '--:--';
  const wholeSeconds = Math.max(0, Math.floor(seconds));
  return `${Math.floor(wholeSeconds / 60)}:${String(wholeSeconds % 60).padStart(2, '0')}`;
}

const PlayLogDisplay = ({ plays = [], onPlayClick, showHeading = true }: PlayLogDisplayProps) => {
  const scrollRef = useRef<HTMLDivElement>(null);
  const prevLengthRef = useRef(plays?.length || 0);
  const initialScrollDone = useRef(false);
  
  // Scroll to bottom when:
  // 1. Component first mounts with existing plays (loading from save)
  // 2. New plays are added
  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;
    
    const currentLength = plays?.length || 0;
    
    // Scroll on initial load OR when plays are added
    if ((currentLength > 0 && !initialScrollDone.current) || 
        (currentLength > prevLengthRef.current)) {
      requestAnimationFrame(() => {
        if (scrollRef.current) {
          scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
        }
      });
      initialScrollDone.current = true;
    }
    
    prevLengthRef.current = currentLength;
  }, [plays?.length]);
  
  return (
    <div className="w-full">
      {showHeading && <div className="text-white font-bold mb-2">PLAY LOG</div>}
      <div ref={scrollRef} className="h-64 overflow-y-auto border rounded p-2 space-y-1">
        {plays && plays.length > 0 ? plays.map((play, index) => {
          const teams = derivePlayLogDisplayTeams(play) as
            { offenseTeam: string; defenseTeam: string; playerTeam: string } | null;
          const offenseTeam = teams?.offenseTeam ?? play.offenseTeam;
          const defenseTeam = teams?.defenseTeam ?? play.defenseTeam;
          const playerTeam = teams?.playerTeam ?? play.playerTeam;
          const offenseCall = play.offenseCall || legacyCallName(play.offensePlay, LEGACY_OFFENSE_CALL_NAMES);
          const defenseCall = play.defenseCall || legacyCallName(play.defensePlay, LEGACY_DEFENSE_CALL_NAMES);
          const resultText = play.narrative || play.description || play.headline || '';
          const isPuntPlay = offenseCall.split('[')[0].trim().toLowerCase() === 'punt';
          const puntCancelled = isPuntPlay && resultText.toLowerCase().includes('punt result cancelled');
          return (
          <div
            key={index}
            onClick={() => onPlayClick?.(play)}
            className="cursor-pointer p-2 rounded hover:bg-gray-700 bg-gray-800/50"
          >
            <div className="flex justify-between items-start mb-1">
              <div className="text-xs text-gray-300">
                <span className="font-bold">{formatPeriod(play.quarter)}</span>{' '}
                {formatClock(play.timeRemaining)}
              </div>
              <div className="text-xs text-gray-400">
                {offenseTeam} vs {defenseTeam}
              </div>
            </div>
            
            <div className="text-xs text-yellow-400 mb-1">
              {play.down && play.yardsToGo ? 
                `${play.down}&${play.yardsToGo} at ${play.fieldPosition || formatFieldPosition(play.lineOfScrimmage, play.possession, play.homeTeamAbbrev || '', play.awayTeamAbbrev || '', play.humanIsHome)}` : 
                '1st & 10'
              }
            </div>
            
            {(defenseCall || offenseCall) && (
              <div className="text-xs text-gray-300 mb-1 space-y-0.5">
                {defenseCall && (
                  <div className={playerTeam === offenseTeam ? "text-red-400" : "text-green-400"}>
                    Defense: {defenseCall}
                  </div>
                )}
                {offenseCall && (
                  <div className={playerTeam === offenseTeam ? "text-green-400" : "text-red-400"}>
                    Offense runs: {offenseCall}
                  </div>
                )}
              </div>
            )}
            
            {resultText && (
              <div className="text-sm text-white font-medium">
                <span className="mr-1 text-gray-400">►</span>
                {offenseCall && <span className="font-semibold">{offenseCall}: </span>}
                <span>{resultText}</span>
                {play.turnover && (
                  <span className="ml-2 text-xs font-bold text-red-400">TURNOVER</span>
                )}
              </div>
            )}
            {play.trace && (
              <div className="mt-1 pl-2 font-mono text-xs text-gray-400 break-words">{play.trace}</div>
            )}
            {play.commentary && (
              <div className="text-xs text-white/80 mt-1">{play.commentary}</div>
            )}
            {play.ruleExplanation && (
              <div className="text-xs text-amber-200 mt-1">{play.ruleExplanation}</div>
            )}
            
            {play.yards !== undefined && play.yards !== 0 && resultText && !puntCancelled && (
              <div className={`text-xs ${play.yards > 0 ? 'text-green-400' : 'text-red-400'}`}>
                {isPuntPlay ?
                  `Punt: ${Math.abs(play.yards)} yards` : 
                  play.yards > 0 ? `+${play.yards} yards` : `${play.yards} yards`}
              </div>
            )}
            
            {play.newPosition !== undefined && (
              <div className="text-xs text-gray-400">
                New: {play.newFieldPosition || formatFieldPosition(play.newPosition, play.possession, play.homeTeamAbbrev || '', play.awayTeamAbbrev || '', play.humanIsHome)}
              </div>
            )}
            
            {play.scoreChange && (
              <div className="text-xs font-bold text-yellow-400 mt-1">
                {play.scoreChange}
              </div>
            )}
          </div>
          );
        }) : (
          <div className="text-gray-400 text-sm">No plays yet</div>
        )}
      </div>
    </div>
  );
};

export default PlayLogDisplay;
