# Graph model

**Status: stub.** Written in milestones M6 (in-memory store) and M7 (Neo4j).

Nodes `Database`, `Table`, `Column`, `MapInfo`; edges `HAS_TABLE`, `HAS_COLUMN`, `REFERENCES`
(foreign key), `SAME_ENTITY_AS` (cross-database link) and the derived `JOINS`. The first draft is in
`specs/offline_map_build_spec.md`, section 8. The read contract for Part 2 is in section 3 (P10).
