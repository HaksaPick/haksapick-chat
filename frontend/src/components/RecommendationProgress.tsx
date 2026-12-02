import React from 'react';
import { recommendationMessage, type RecommendationProgress as Progress } from '../recommendationProgress';

/** Bouncing dots adapted from mobinkakei (Mobeen), MIT. See THIRD_PARTY_NOTICES.md. */
export function RecommendationProgress({ progress, error, compact = false }: {
  progress: Progress | null; error?: string | null; compact?: boolean;
}) {
  if (!progress && !error) return null;
  const message = error ? { title: '추천 처리 상태를 확인하지 못했어요', detail: error, animated: false } : recommendationMessage(progress!);
  const stopped = !!error || progress?.state === 'blocked' || progress?.state === 'failed';
  return <div className={`hw-recommendation-progress${compact ? ' hw-recommendation-progress--compact' : ''}${stopped ? ' hw-recommendation-progress--stopped' : ''}`}
    role="status" aria-live="polite" aria-atomic="true" data-state={error ? 'unavailable' : progress?.state}>
    {message.animated && <div className="hw-recommendation-loader" aria-hidden="true">
      <div className="hw-recommendation-loader__dot" /><div className="hw-recommendation-loader__dot" /><div className="hw-recommendation-loader__dot" />
      <div className="hw-recommendation-loader__shadow" /><div className="hw-recommendation-loader__shadow" /><div className="hw-recommendation-loader__shadow" />
    </div>}
    {!message.animated && <span className="hw-recommendation-progress__symbol" aria-hidden="true">{progress?.state === 'completed' && !error ? '✓' : stopped ? '!' : '·'}</span>}
    <div><h2>{message.title}</h2><p>{message.detail}</p>
      {!error && progress?.state === 'completed' && !compact && <p>현재 목록에 표시할 공지가 없어요. 관심 조건을 바꾸거나 나중에 다시 확인해 주세요.</p>}
    </div>
  </div>;
}
