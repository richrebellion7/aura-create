# AGENTS.md

- Read `docs/SPEC.md` before starting any task. Work only on the current milestone.
- The LLM outputs Timeline JSON only. Never execute model-generated strings as shell, SQL or code.
- No mock implementations in app code. Mocks are allowed only inside `tests/`. If a real integration is blocked, stop and report the blocker.
- Every feature ships with tests and meets the acceptance criteria listed for its milestone. Run the tests and the app, then report real results.
- Every table and query is scoped by `user_id`. Add a cross-user access test for every new endpoint.
- All AI outputs are validated against Pydantic schemas. Cache by content hash.
- Keep module boundaries: modules talk through service interfaces, not each other's tables.
- Pin dependency versions. Document env vars in `.env.example`. Never commit secrets.
- Small commits, one concern each, with clear messages. Update docs when contracts change.
- If the spec and reality disagree, update the spec in the same change and say so.
