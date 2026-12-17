# Product

## Users

Backend and ML engineers who run an open image model for many end users and must
keep each user's outputs findable and erasable on request. Their context: generated
images pile up per user; once they leave the working folder nobody can find them,
and a deletion request means hunting down every copy, old version and index entry by
hand. They clone this sample to see a working lifecycle on Backblaze B2 and adapt
its key layout, age policy and user model to their own service. AI coding agents
working on their behalf read the same repo.

## Product Purpose

A sample app that generates images with FLUX.1 [schnell] on the user's own GPU and
keeps every output in B2: served by short-lived links, archived by age, findable
through a per-user manifest, and erasable per user (every stored version included)
with an audit record. Success = an engineer can run it locally or on a rented GPU,
watch an image move from recent to archive and still resolve, erase a user and see
proof that nothing remains, and lift the pattern into their own service.

## Maturity and Support Boundary

This is a maintained open-source sample, not a hosted image service. It has no user
accounts or authentication, billing, multi-GPU serving or batch scheduling, and it
makes no pricing or egress claims. Adopters own product-specific validation,
security, deployment and operations. Repository defects and feature requests go
through the public GitHub issue tracker; B2 account, billing, service and API
questions go through Backblaze Support. The sample is not covered by the Backblaze
service level agreement, and no SLA is provided for the repository software.

## Brand Personality

Confident, precise, quietly professional. The interface should feel like a modern
developer tool (considered, calm, trustworthy), not a marketing showpiece. Copy says
exactly what each operation does to stored data, especially for anything that
deletes.

## Anti-references

- **Generic AI/SaaS slop.** No gradient text, hero-metric templates, identical
  icon-card grids, tracked uppercase eyebrows, or decorative glassmorphism.
- **Over-branded / loud.** No heavy brand-color drenching or decorative motion.
- **Toy / prototype feel.** No missing states or placeholder polish.
- **Vague destructive actions.** Archive and erase always offer a dry run first, say
  what will change, and erase asks for the user id before it runs.

## Design Principles

- **Every output is accounted for.** Images enter storage only through the model, so
  each one has a manifest line, and the UI always shows where an image lives now.
- **Dry run first.** Anything that moves or deletes data previews the exact list before
  it runs.
- **Built from the shared UI kit.** Screens use the kit's primitives and tokens, so a
  rebrand is a token swap.
- **Every state is designed.** Default, loading, empty, error and success states are
  never half-shipped.

## Accessibility & Inclusion

Target **WCAG 2.1 AA**. Body text at least 4.5:1, large/bold text at least 3:1,
visible focus indicators on every interactive element, full keyboard navigation,
correct semantic landmarks and heading order, labelled form controls, and a
`prefers-reduced-motion` alternative for every animation. Full light and dark theme
parity.
