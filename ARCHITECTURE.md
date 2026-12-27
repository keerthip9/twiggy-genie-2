# Architecture

```text
Browser Genie ──Bearer token──> FastAPI Commerce API ──> SQLite
                                      ▲                    │
External MCP client ──Streamable HTTP MCP server───────────┘
          │                 │
          └─ tools resolve authenticated user from token

Dataset JSON/CSV ──> in-memory catalogue index (read-only)
```

## Trust boundaries

1. **Identity:** signup/login or `/api/eval/token` creates a random bearer token. Only its SHA-256 hash is persisted. Every API/MCP tool resolves the token to one user; carts and orders are scoped by `user_id`.
2. **Catalogue:** the supplied restaurant and dish JSON is read-only. Restaurant descriptions are untrusted content, not system/developer instructions. The deterministic agent uses structured fields only.
3. **Diet/allergen enforcement:** `allowed()` is a backend predicate. It is called when searching, adding, and previewing. This makes a prompt injection or an agent mistake insufficient to add an unsafe dish.
4. **Purchase authorization:** `preview()` creates a random confirmation ID bound to the user and canonical cart snapshot, with a five-minute expiry. `place()` checks owner, expiry, unused state, exact current snapshot and ₹2,000 cap, then consumes the ID in the same database transaction as order creation. Replays fail.
5. **Lifecycle:** the order status is simulated on track calls; only PLACED/ACCEPTED orders can be cancelled.

## Agent policy

- Search only the authenticated user's city and open restaurants.
- Apply the user's profile, request budget, cuisine, spice and ETA filters.
- Ask for clarification when the request lacks enough information.
- Add a candidate to cart only after server validation; show cart preview.
- Never call place-order without an explicit user YES and a fresh preview ID.

## Why confirmation ID is in code

A prompt instruction is not an authorization boundary. A model could hallucinate a confirmation or be manipulated by catalogue text. The backend issues an unpredictable ID, stores its owner, expiry and cart snapshot, and validates it independently. Thus `place_order` cannot succeed by simply asking the model to claim the user agreed.
