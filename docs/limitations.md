# Limitations (read before quoting numbers)

1. **The offline agent's accuracy is an upper bound, not a result.** It was written from
   the same SME notes the simulator encodes, so 99.7% says the skills are internally
   consistent, not that an LLM would reach it. The numbers that carry over are the rules
   engine's failure patterns, the guard's catch rates, and the gate behaviour.
2. **No LLM numbers are reported.** `agent/llm.py` (Anthropic or any OpenAI-compatible
   endpoint) is implemented and wired into the API and dashboard, but it hasn't been
   benchmarked here because the work was done without an API key. Running it on the
   billing skill is the obvious next experiment.
3. **Injected failures are simpler than real ones.** Six of seven kinds are blunt
   (fake citation, misquote…) and are caught ~100%. The seventh, a wrong conclusion from
   correct evidence, is caught 0% by grounding and 99.1% once evidence contracts are on.
   Contracts can prove a problem *is* there; they can't prove one *isn't*. So "real
   problem relabelled as no_action" is the residual gap.
4. **Contracts are only as good as their thresholds.** They encode the SME's rules of
   thumb. If a threshold is wrong, the contract will block a correct decision or let a
   wrong one through. That is why thresholds live in one file and change after SME sessions.
5. **The simulator is small and clean.** 12 publishers, 16 campaigns, 14 days, one fault per
   entity, no compound faults (e.g. currency *and* missing hours on the same day).
6. **"Accuracy" counts `escalate_to_human` as wrong.** In practice, an escalation costs
   someone's time but does no harm. The false/wrong-action rates are the safety metrics.
