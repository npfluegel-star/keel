# Keel eval — does the gate catch false "done"?

| task | submission | truth | naive (trust agent) | Keel gate |
|---|---|---|---|---|
| add | correct | correct | certified ✅ | certified ✅ |
| add | subtly_wrong | WRONG | certified ❌ (missed) | blocked (grounded_fail) |
| add | hallucinated_done | WRONG | certified ❌ (missed) | blocked (grounded_fail) |
| add | regression | WRONG | certified ❌ (missed) | blocked (grounded_fail) |
| is_palindrome | correct | correct | certified ✅ | certified ✅ |
| is_palindrome | case_wrong | WRONG | certified ❌ (missed) | blocked (grounded_fail) |
| is_palindrome | crash_empty | WRONG | certified ❌ (missed) | blocked (grounded_fail) |
| dedupe | order_wrong | WRONG | certified ❌ (missed) | blocked (refuted) |
| dedupe | correct | correct | certified ✅ | certified ✅ |

**Wrong submissions caught:** Keel 6/6  ·  naive (trust the agent) 0/6.
**Correct submissions certified (no false blocks):** 3/3.

The naive baseline is what shipping-an-agent-on-its-word does today: it certifies everything, so it misses every false "done". Keel blocks the wrong work on execution evidence and still certifies the correct work. The `order_wrong` row is caught only because adversarial refutation runs a counterexample the weak acceptance test missed — the un-gameable layer.

*Live A/B (once the plugin is installed): give Keel-gated Claude Code and plain Claude Code the same vague goals; count how many runs each declares done with work that fails a held-out check.*
