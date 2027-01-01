# The Build Pipeline

## p. 1

The release pipeline ensures that only fully passing builds reach deployment by stopping the release process if any single check fails.

### Key terms

- release pipeline — Release pipeline: A sequence of automated steps that move code through various stages of development to production.

- build — Build: The process of compiling and testing code to create a version of a software application.

- deploy — Deploy: The process of moving a tested and approved build to a production environment for use by end-users.

- check — Check: A test or verification step in the release pipeline that ensures a build meets certain quality standards before proceeding to the next stage.

```mermaid
flowchart
  A[Build Pipeline] --> B[Compile]
  B --> C[Test]
  C --> D[Deploy]
  C --> E[Stop if check fails]
```

### p. 1

> Test stops the release if a single check fails.

The release pipeline halts deployment if any test fails. A 'check' refers to a test or verification step in the release process.

Context — The release pipeline stops the deployment process if any test fails.

Connection — Test stops the release if a single check fails.
