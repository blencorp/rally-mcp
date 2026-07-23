---
type: story
name: User Story
fields:
  Name: "{{ title }}"
---
## User Story
As a {{ role | default("user") }}, I want {{ want | default(title) }} so that {{ benefit | default("I get value") }}.

## Acceptance Criteria
{{ acceptance_criteria | default("- [ ] TODO: define acceptance criteria") }}

## Notes
{{ notes | default("") }}
