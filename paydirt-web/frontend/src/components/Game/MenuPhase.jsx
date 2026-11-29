import { browserMode } from '../../runtime/gameFetch';
import React, { useState, useEffect } from 'react';
import { useGameStore } from '../../store/gameStore';

const MenuPhase = ({ onNewGame, onOpenGuide, onOpenSeasons, onOpenSaves }) => {
  const [hasSavedGame, setHasSavedGame] = useState(false);
  const [hasSavedReplay, setHasSavedReplay] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const { reset, loadReplay, clearReplay, setGamePhase, gamePhase } = useGameStore();

  useEffect(() => {
    try {
      setHasSavedGame(localStorage.getItem('paydirt_save') !== null);
      setHasSavedReplay(localStorage.getItem('paydirt_replay') !== null);
    } catch {
      setHasSavedGame(false);
      setHasSavedReplay(false);
    }
  }, []);

  // If gamePhase is not 'menu', don't render MenuPhase (after all hooks)
  if (gamePhase !== 'menu' && !isLoading) {
    return null;
  }
  
  const handleNewGame = () => {
    reset();
    onNewGame();
  };
  
  const handleLoadGame = () => {
    if (onOpenSaves) onOpenSaves();
    else setGamePhase('saves');
  };
  
  const handleLoadReplay = () => {
    setIsLoading(true);
    loadReplay()
      .then(() => {
        // State is already updated in store, App will re-render
      })
      .catch(err => {
        console.error('Failed to load replay:', err.message || err);
        alert('Failed to load replay: ' + (err.message || 'Unknown error') + '. Check console for details.');
        setIsLoading(false);
      });
  };
  
  const handleClearReplay = () => {
    clearReplay();
    setHasSavedReplay(false);
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-gray-900">
      <div className="text-center">
        <h1 className="text-5xl font-bold text-white mb-4 tracking-wider">
          PAYDIRT
        </h1>
        <p className="text-gray-400 text-xl mb-12">
          Classic Football Board Game
        </p>
        {browserMode && <p className="text-gray-400 mb-6">Public seasons: 1977, 1983, 2024, 2025 and 2026 sample teams</p>}
        <div className="space-y-4 flex flex-col items-center">
          {onOpenSeasons && <button onClick={onOpenSeasons} className="w-64 px-8 py-4 bg-amber-500 text-gray-950 rounded-lg font-bold hover:bg-amber-400 text-xl">SEASONS</button>}
          {onOpenSaves && <button onClick={onOpenSaves} className="w-64 px-8 py-4 bg-green-700 text-white rounded-lg font-bold hover:bg-green-600 text-xl">SAVED GAMES</button>}
          <button
            onClick={handleNewGame}
            className="w-64 px-8 py-4 bg-blue-600 text-white rounded-lg font-bold hover:bg-blue-700 transition-all transform hover:scale-105 text-xl"
          >
            NEW GAME
          </button>
          {!browserMode && hasSavedGame && (
            <button
              onClick={handleLoadGame}
              className="w-64 px-8 py-4 bg-green-600 text-white rounded-lg font-bold hover:bg-green-700 transition-all transform hover:scale-105 text-xl"
            >
              LOAD GAME
            </button>
          )}
          {!browserMode && hasSavedReplay && (
            <div className="space-y-2">
              <button
                onClick={handleLoadReplay}
                className="w-64 px-8 py-4 bg-purple-600 text-white rounded-lg font-bold hover:bg-purple-700 transition-all transform hover:scale-105 text-xl"
              >
                LOAD REPLAY
              </button>
              <button
                onClick={handleClearReplay}
                className="w-64 px-4 py-2 bg-gray-700 text-white rounded-lg hover:bg-gray-600 transition-all text-sm"
              >
                Clear Saved Replay
              </button>
            </div>
          )}
        </div>
        <div className="mt-8">
          <button
            onClick={onOpenGuide}
            className="w-64 px-8 py-3 bg-gray-700 text-white rounded-lg font-bold hover:bg-gray-600 transition-all text-lg"
          >
            GUIDE
          </button>
        </div>
        <p className="text-gray-500 text-sm mt-4">
          {browserMode ? 'Saved games stay in the same browser profile. Export a copy before clearing site data.' : 'Tip: Save Replay during gameplay to capture the exact state for debugging'}
        </p>
      </div>
    </div>
  );
};

export default MenuPhase;
