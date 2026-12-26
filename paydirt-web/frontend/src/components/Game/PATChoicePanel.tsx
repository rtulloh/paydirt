import { useEffect, useState } from 'react';

interface PATChoicePanelProps {
  canGoForTwo?: boolean;
  cpuShouldGoForTwo?: boolean;
  scoringTeamIsPlayer?: boolean;
  disabled?: boolean;
  onPatKick?: () => void;
  onPatTwoPoint?: (play: string) => void;
  onCpuPat?: () => void;
  onCpuTwoPoint?: () => void;
}

const TWO_POINT_RUNS = [
  { key: '1', name: 'Line Plunge' },
  { key: '2', name: 'Off Tackle' },
  { key: '3', name: 'End Run' },
  { key: '4', name: 'Draw' },
];

const TWO_POINT_PASSES = [
  { key: '5', name: 'Screen' },
  { key: '6', name: 'Short Pass' },
  { key: '7', name: 'Medium Pass' },
  { key: '8', name: 'Long Pass' },
  { key: '9', name: 'TE Short/Long' },
];

const PATChoicePanel = ({ 
  canGoForTwo, 
  cpuShouldGoForTwo, 
  scoringTeamIsPlayer, 
  disabled = false,
  onPatKick, 
  onPatTwoPoint, 
  onCpuPat, 
  onCpuTwoPoint 
}: PATChoicePanelProps) => {
  const [selectingTwoPoint, setSelectingTwoPoint] = useState(false);
  const [selectedPlay, setSelectedPlay] = useState('');

  useEffect(() => {
    if (!canGoForTwo) {
      setSelectingTwoPoint(false);
      setSelectedPlay('');
    }
  }, [canGoForTwo]);

  if (!scoringTeamIsPlayer) {
    return null;
  }

  const handleBack = () => {
    setSelectingTwoPoint(false);
    setSelectedPlay('');
  };

  const handleSubmitTwoPoint = () => {
    if (disabled || !canGoForTwo || !selectedPlay) return;
    onPatTwoPoint?.(selectedPlay);
  };

  if (selectingTwoPoint && canGoForTwo) {
    const renderPlayButton = (play: { key: string; name: string }) => (
      <button
        key={play.key}
        type="button"
        aria-pressed={selectedPlay === play.key}
        disabled={disabled}
        onClick={() => setSelectedPlay(play.key)}
        data-testid={`two-point-play-${play.key}`}
        className={`rounded-lg p-2 flex flex-col items-center justify-center transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${selectedPlay === play.key ? 'bg-yellow-600 ring-2 ring-yellow-300' : 'bg-gray-700 hover:bg-gray-600'}`}
      >
        <span className="text-lg font-bold text-white">{play.key}</span>
        <span className="text-[11px] leading-tight text-gray-100">{play.name}</span>
      </button>
    );

    return (
      <div className="bg-green-700 rounded-lg px-4 py-4 text-center border-2 border-green-500">
        <div className="text-xl font-bold text-white">SELECT TWO-POINT PLAY</div>
        <div className="text-sm text-green-100 mt-1 mb-3">Choose a run or pass from the 2-yard line.</div>
        <div className="text-[10px] text-green-200 mb-1 uppercase text-left">Runs</div>
        <div className="grid grid-cols-4 gap-2 mb-3">
          {TWO_POINT_RUNS.map(renderPlayButton)}
        </div>
        <div className="text-[10px] text-green-200 mb-1 uppercase text-left">Passes</div>
        <div className="grid grid-cols-5 gap-2 mb-3">
          {TWO_POINT_PASSES.map(renderPlayButton)}
        </div>
        <div className="flex justify-center gap-3">
          <button
            type="button"
            onClick={handleBack}
            disabled={disabled}
            className="px-5 py-2 bg-gray-700 text-white rounded-lg font-bold hover:bg-gray-600 disabled:cursor-not-allowed disabled:opacity-50"
          >
            BACK
          </button>
          <button
            type="button"
            onClick={handleSubmitTwoPoint}
            disabled={disabled || !selectedPlay}
            className="px-5 py-2 bg-red-600 text-white rounded-lg font-bold hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            TRY 2 POINTS
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="bg-green-700 rounded-lg px-4 py-4 text-center border-2 border-green-500">
      <div className="text-xl font-bold text-white mb-3">EXTRA POINT!</div>
      <div className="flex justify-center gap-4">
        <button
          type="button"
          onClick={onPatKick}
          disabled={disabled}
          className="px-6 py-3 bg-blue-600 text-white rounded-lg font-bold hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50 transition-all"
        >
          KICK XP (1 PT)
        </button>
        {canGoForTwo && (
          <button
            type="button"
            onClick={() => setSelectingTwoPoint(true)}
            disabled={disabled}
            className="px-6 py-3 bg-red-600 text-white rounded-lg font-bold hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-50 transition-all"
          >
            GO FOR 2!
          </button>
        )}
      </div>
    </div>
  );
};

export default PATChoicePanel;
