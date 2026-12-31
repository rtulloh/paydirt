import React from 'react';

const FieldGoalWarningPanel = ({ advice, onConfirm, onCancel }) => {
  if (!advice?.warning) return null;
  const label = advice.advice_label || `${advice.statistical_distance || ''} yd`;
  const message = advice.warning_message || advice.warning;

  return (
    <div
      role="alertdialog"
      aria-label="Field goal attempt warning"
      data-testid="field-goal-warning"
      className="rounded-lg bg-red-900 px-4 py-4 text-center"
    >
      <div className="mb-1 text-xl font-bold text-white">FIELD GOAL WARNING</div>
      <div className="mb-2 text-sm text-amber-200">{label}</div>
      <p className="mb-4 text-sm text-white">{message}</p>
      <div className="flex justify-center gap-2">
        <button
          type="button"
          onClick={onConfirm}
          className="rounded-lg bg-blue-600 px-6 py-3 font-bold text-white hover:bg-blue-700"
        >
          TRY ANYWAY
        </button>
        <button
          type="button"
          onClick={onCancel}
          className="rounded-lg bg-gray-600 px-6 py-3 font-bold text-white hover:bg-gray-700"
        >
          CANCEL
        </button>
      </div>
    </div>
  );
};

export default FieldGoalWarningPanel;
