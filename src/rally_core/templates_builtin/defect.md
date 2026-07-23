---
type: defect
name: Defect
fields:
  Name: "{{ title }}"
  Severity: "{{ severity | default('Major Problem') }}"
  Priority: "{{ priority | default('High Attention') }}"
---
## Summary
{{ summary | default(title) }}

## Steps to Reproduce
{{ steps | default("1. TODO") }}

## Expected Result
{{ expected | default("TODO") }}

## Actual Result
{{ actual | default("TODO") }}

## Environment
{{ environment | default("") }}
