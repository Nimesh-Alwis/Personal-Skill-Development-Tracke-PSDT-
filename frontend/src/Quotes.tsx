import { useCallback, useEffect, useState } from 'react';
import { Pause, Play, Quote, SkipForward } from 'lucide-react';
import { AnimatePresence, motion, useReducedMotion } from 'motion/react';
import { Button } from './ui';
import quoteText from './motivational-quotes.txt?raw';
import { nextQuotePair, parseQuotes } from './quoteRotation';

const quotes = parseQuotes(quoteText);
const rotationMs = 12000;

export function useDashboardQuotes(active: boolean, reduceMotion: boolean) {
  const prefersReducedMotion = useReducedMotion();
  const reduced = reduceMotion || Boolean(prefersReducedMotion);
  const [position, setPosition] = useState(() => 2 * Math.floor(Math.random() * (quotes.length / 2)));
  const [autoplay, setAutoplay] = useState<boolean>();
  const playing = autoplay ?? !reduced;

  const next = useCallback(() => {
    setPosition(current => nextQuotePair(current, quotes.length));
  }, []);

  useEffect(() => {
    if (!active || !playing) return;
    const timeout = window.setTimeout(next, rotationMs);
    return () => window.clearTimeout(timeout);
  }, [active, next, playing, position]);

  return {
    topQuote: quotes[position],
    featuredQuote: quotes[(position + 1) % quotes.length],
    reduced,
    playing,
    next,
    toggle: () => setAutoplay(!playing),
  };
}

export function AnimatedQuote({ text, reduced }: { text: string; reduced: boolean }) {
  if (reduced) return <p>{text}</p>;
  return <AnimatePresence initial={false} mode="wait">
    <motion.p key={text} initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -4 }} transition={{ duration: 0.24 }}>
      {text}
    </motion.p>
  </AnimatePresence>;
}

export function FeaturedQuote({ quotes }: { quotes: ReturnType<typeof useDashboardQuotes> }) {
  return <section className="featured-quote" aria-label="Motivational quotes">
    <Quote size={19} aria-hidden="true" />
    <blockquote><AnimatedQuote text={quotes.featuredQuote} reduced={quotes.reduced} /></blockquote>
    <div className="quote-controls">
      <Button className="icon subtle" aria-label={quotes.playing ? 'Pause quotes' : 'Play quotes'}
        title={quotes.playing ? 'Pause quotes' : 'Play quotes'} onClick={quotes.toggle}>
        {quotes.playing ? <Pause size={15} /> : <Play size={15} />}
      </Button>
      <Button className="icon subtle" aria-label="Next quotes" title="Next quotes" onClick={quotes.next}>
        <SkipForward size={15} />
      </Button>
    </div>
  </section>;
}
