# Recommended tools and languages

## Recommendation at a glance

For this swipe-first shopping app, use **Flutter with Dart for the mobile client**, and keep **Python for the recommendation and backend work**. Use **SQL with PostgreSQL** for durable application data.

This gives the app a single cross-platform UI codebase with good control over touch gestures and animation, while retaining Python for the project's recommendation research and data work. The app is developed on a Windows desktop: Android development and testing can be done locally. Building and signing an iOS release still needs macOS and Xcode, so plan for access to a Mac or a macOS CI/build service when iOS delivery is required. Flutter's supported development environments include Windows, while its iOS setup is macOS-only. See the [Flutter FAQ](https://docs.flutter.dev/resources/faq) and [Flutter iOS setup](https://docs.flutter.dev/platform-integration/ios/setup).

### Recommended languages

| Area | Recommendation | Use it for |
|---|---|---|
| Mobile app | **Dart** | Flutter screens, swipe interactions, local state, API calls, and app packaging. |
| Backend and recommender | **Python** | APIs, event processing, offline analysis, recommendation model training, and ranking services. |
| Persistent data | **SQL** | Schema, queries, migrations, reports, and operational data in PostgreSQL. |
| Optional web/admin tools | **TypeScript** | Only if the team builds a custom web dashboard or selects a TypeScript mobile alternative. |

Do not use Python as the primary language for the production mobile UI. The existing Python project is useful for algorithm research and backend/model code, but the mobile app should use a mobile-focused client framework.

## Mobile stack

### Core tools

| Tool | Recommendation | Purpose / notes |
|---|---|---|
| Mobile UI framework | [Flutter](https://flutter.dev/) | Build Android and iOS apps from one Dart codebase. Its widget and animation model fits a custom card stack and gesture feedback. |
| Language / SDK | [Dart](https://dart.dev/) and [Flutter SDK](https://docs.flutter.dev/install) | Install the stable Flutter SDK and use the Dart SDK bundled with it. Pin the Flutter channel/version for a project rather than mixing arbitrary SDK versions across developers. |
| Main editor | [Visual Studio Code](https://code.visualstudio.com/) with the official Flutter and Dart extensions | Lightweight editor, integrated terminal, debugger, formatting, and Flutter tooling. |
| Android tooling | [Android Studio](https://developer.android.com/studio) | Install Android SDK/platform tools and create Android Virtual Devices (AVDs). The Android Emulator is included with Android Studio. [Android Emulator guide](https://developer.android.com/studio/run/emulator) |
| Android device testing | Android Emulator plus at least one physical Android phone | Emulator covers common screen/API configurations; a physical device catches touch, performance, camera/network, and vendor-specific differences. |
| UI/UX design | [Figma](https://www.figma.com/) | Screen flows, card states, cart/checkout designs, clickable prototypes, and design handoff. Keep components and spacing rules consistent. |
| Package registry | [pub.dev](https://pub.dev/) | Flutter/Dart packages. Check maintenance, supported platforms, issue activity, permissions, and licensing before adding a dependency. |

Possible Flutter packages to evaluate (select only when a need exists):

- Routing: [`go_router`](https://pub.dev/packages/go_router).
- State management: [`flutter_riverpod`](https://pub.dev/packages/flutter_riverpod). Keep cart and session state ownership explicit; the backend remains authoritative for inventory, prices, and orders.
- HTTP: [`dio`](https://pub.dev/packages/dio) or Dart's built-in `http` package. Generate or validate an API client from the backend's OpenAPI schema where useful.
- Image caching: [`cached_network_image`](https://pub.dev/packages/cached_network_image), after checking that it meets current platform and licensing needs.
- Swipe behavior: begin with Flutter's built-in gesture/animation primitives. Add a swipe package only if it provides needed accessibility and undo behavior without locking the app into an inflexible card design.

These are candidates, not required dependencies. Keep the initial mobile package set small.

## Windows desktop setup

- [ ] Install Git for Windows and a Git GUI only if desired (for example, GitHub Desktop).
- [ ] Install Flutter using the current official Windows setup guide and verify `flutter doctor` reports the Android toolchain correctly.
- [ ] Install Visual Studio Code and Flutter/Dart extensions.
- [ ] Install Android Studio, Android SDK command-line/platform tools, and at least one AVD.
- [ ] Enable hardware virtualization according to the PC and Android Emulator setup requirements.
- [ ] Connect a physical Android phone with developer options/USB debugging for device checks.
- [ ] Install Python in a project-managed virtual environment for backend/recommendation work; use a dependency lock file and consistent Python version.
- [ ] Install Docker Desktop only if using containers locally (for example, PostgreSQL, Redis, and the API); it is optional for a simple first prototype.
- [ ] Keep secrets and personal/customer data out of source control and local sample data.

The Android Emulator is suitable for trying multiple virtual device profiles, but the official Android guidance recommends physical-device checks for behavior the emulator cannot reproduce. [Android Emulator guide](https://developer.android.com/studio/run/emulator)

### iOS planning while working on Windows

- [ ] Develop the shared Flutter UI and Android version on Windows.
- [ ] Get iOS compilation and signing into the delivery plan before the iOS launch date.
- [ ] Use a Mac with Xcode for iOS simulator/device builds, signing, and App Store submission, or select a reputable macOS CI/build provider.
- [ ] Arrange access to a physical iPhone for real-device checks; a Windows Android emulator does not validate iOS behavior.
- [ ] Validate every native Flutter plugin on both Android and iOS before depending on it.

Flutter's iOS build setup requires macOS and Xcode. If the main workstation is Windows, this is a build infrastructure requirement rather than a limitation in writing the shared Dart UI. [Flutter platform integration](https://docs.flutter.dev/platform-integration) · [GitHub-hosted runners](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job)

## Alternative mobile choice

Choose **React Native with TypeScript and Expo** instead if the developers already have strong JavaScript/TypeScript experience, or if sharing code and skills with a TypeScript web product is a major benefit. Expo can simplify the development workflow, and its tools support development from Windows; iOS simulator availability remains a Mac limitation. [React Native environment setup](https://reactnative.dev/docs/set-up-your-environment) · [Expo iOS simulator](https://docs.expo.dev/workflow/ios-simulator/)

| Option | Choose it when | Trade-off for this project |
|---|---|---|
| **Flutter + Dart (recommended)** | The team is open to learning Dart and wants fine control over a custom, animated swipe interface. | Separate language from the Python backend; still needs Mac/Xcode for iOS builds. |
| React Native + TypeScript + Expo | The team already knows TypeScript or wants shared TypeScript code with a web client. | Native module and package compatibility need checking; iOS simulator/build requirements still involve macOS. |
| Native Swift + Kotlin | Platform-specific behavior, native integrations, or separate platform teams dominate the requirements. | Two application codebases and a larger implementation/maintenance effort. |

Do not select a framework because of a swipe-demo video alone. Prototype the card gestures, accessibility controls, image loading, and interrupted-network states before committing to a third-party gesture package.

## Backend, database, and API tools

### Recommended starting stack

| Area | Recommendation | Purpose / notes |
|---|---|---|
| API language/framework | **Python + [FastAPI](https://fastapi.tiangolo.com/)** | Expose catalogue, recommendation, session, cart, and order APIs. FastAPI uses Python type hints and produces OpenAPI documentation. |
| Request/response validation | Pydantic (used by FastAPI) | Validate API payloads and catalogue imports at service boundaries. |
| Main database | **[PostgreSQL](https://www.postgresql.org/docs/)** | Users, products, variants, offers, impressions, actions, carts, and orders. Keep order and event records durable and relational where transaction integrity matters. |
| Database access | SQLAlchemy 2.x or SQLModel | Choose one ORM/data-access approach; avoid maintaining duplicate model layers without a reason. |
| Schema changes | Alembic | Apply reviewed, version-controlled database migrations. |
| API contract/client inspection | OpenAPI plus [Bruno](https://www.usebruno.com/) or [Postman](https://www.postman.com/) | Inspect and manually exercise endpoints without relying on the mobile UI during backend work. Keep shared API examples in version control where practical. |
| Local development environment | Docker Desktop + Docker Compose (optional) | Start a repeatable local database and API dependencies. Avoid adding Kubernetes for the first version. |
| Cache / short-lived coordination | Redis, only when measured need appears | Useful later for hot recommendation/session data, rate limits, or queues; PostgreSQL is enough to start many MVPs. |
| Product images | Object storage plus a CDN from the selected cloud provider | Serve catalogue images without embedding them in the app or API server. Keep source image IDs/URLs and image transformations manageable. |

Keep the initial architecture as a mobile client, a Python API, and PostgreSQL. Split out separate services, queues, vector databases, or online model-serving infrastructure only when load or latency measurements justify the added operations. The existing Python workspace is a natural place for the recommender prototype; keep the mobile Flutter app in a clearly named app directory or repository.

### API areas to plan

- [ ] Catalogue/category list and product/variant details.
- [ ] Recommendation request and impression/interaction event ingestion.
- [ ] Cart read/update, with idempotent add/remove operations.
- [ ] Checkout/order creation and order status.
- [ ] Authentication/session identity and user preference management.
- [ ] Health/readiness endpoints for service monitoring.
- [ ] API versioning and backward-compatible mobile-client behavior.

## Recommendation and data-science tools

| Tool | Recommendation | Purpose / notes |
|---|---|---|
| Python environment/package manager | Existing virtual environment is fine for exploration; consider [`uv`](https://docs.astral.sh/uv/) for reproducible project dependency management | Keep notebooks and service dependencies explicit; lock versions for repeatable runs. |
| Data handling | [pandas](https://pandas.pydata.org/) and [NumPy](https://numpy.org/) | Analyze event quality, catalogue distributions, swipe/purchase funnels, and offline ranking datasets. |
| Baseline models | [scikit-learn](https://scikit-learn.org/) | Logistic regression, calibration, feature pipelines, and transparent baselines before complex models. |
| Experiment notebooks | Jupyter, optional | Explore data and hypotheses. Convert stable logic into versioned Python modules/jobs rather than leaving production behavior inside a notebook. |
| Event analytics | Start with PostgreSQL and a small set of explicit product metrics; optionally use [PostHog](https://posthog.com/) or [Firebase Analytics](https://firebase.google.com/products/analytics) | Product funnels and session diagnostics. Ensure event names/IDs are consistent with recommendation exposure and purchase records. |
| Model tracking | MLflow, optional when experiments multiply | Track model parameters, evaluation, and artifacts. Do not make it an MVP dependency without a model lifecycle need. |
| Vector search | Start with PostgreSQL/pgvector or simple batch similarity only if the catalogue warrants it | A dedicated vector database is unnecessary until retrieval size/latency shows it is needed. |

The first production ranker can be a calibrated Python model or a simple hybrid scoring baseline. Prioritize correctly recorded exposures, eventual orders, and inventory eligibility before adding neural or real-time bandit infrastructure.

## Source control, collaboration, and delivery

- **Git**: version all app, backend, schema migrations, and deployment configuration.
- **GitHub**: repository hosting, issues, code review, release tags, and project board. Add a README with local setup steps and supported SDK versions.
- **GitHub Actions**: automate formatting, static checks, application builds, and backend checks on pull requests. Use a macOS runner for iOS build/signing steps when required. [Runner selection](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job)
- **Dart tooling**: `dart format`, `flutter analyze`, and Flutter test/build commands in CI.
- **Python tooling**: Ruff for lint/format, type checking where useful (Pyright or mypy), and a pinned dependency lock.
- **Secrets**: use CI/cloud secret stores; do not commit signing keys, payment keys, database passwords, or environment files containing credentials.
- **Issue tracking**: GitHub Issues/Projects is enough initially; define labels for app, backend, data, design, and release.

## Testing and quality tools

These are tool recommendations, not a claim that the project has been tested.

- **Flutter unit/widget tests**: Flutter's built-in test framework for state, pricing display, gestures, cart behavior, and error states.
- **Flutter integration tests**: `integration_test` for app flows on Android emulator and devices.
- **Cross-platform UI automation**: [Maestro](https://maestro.mobile.dev/) for readable mobile end-to-end flows, if the team wants an external UI automation tool.
- **Backend checks**: pytest, HTTPX/FastAPI test client, and a disposable test database for API and transaction behavior.
- **API workflow checks**: Bruno or Postman collections for a manual/automated smoke path.
- **Real device matrix**: at least one supported Android phone and iPhone before public release; simulators/emulators complement this.
- **Accessibility**: platform screen readers (TalkBack and VoiceOver), large text, keyboard/switch paths where supported, and reduced motion checks.
- **Network/edge conditions**: slow/offline connections, duplicate event delivery, stale product data, payment failures, and interrupted checkout.

## Design, support, and operations tools

| Need | Suggested tool category | Example choices / guidance |
|---|---|---|
| Product design | UI design/prototyping | Figma; include gesture states, accessibility, empty/error/loading states, and checkout before implementation. |
| Crash/error reporting | Mobile and backend error reporting | Sentry or Firebase Crashlytics for mobile; Sentry or cloud-native monitoring for backend. Scrub personal data and payment details. |
| Logs and metrics | Cloud logging/metrics | Use the selected cloud provider's managed tools first; add centralized observability when multiple services or incident needs justify it. |
| Catalog administration | Product information management or a small internal admin UI | Decide who imports/updates client-provided products, fixes bad data, and resolves stock/price issues. Avoid editing production rows directly. |
| User support | Support inbox/ticketing | Choose a process that can find an order by a safe order reference without exposing unrelated user data. |
| Mobile distribution | Google Play Console and App Store Connect | Manage internal/beta tracks, store metadata, screenshots, privacy disclosures, signing, and release approvals. iOS submission requires Apple tooling/account access. |
| Deployment | Managed application hosting + managed PostgreSQL | Select based on target regions, data residency, team operations skills, backup/restore, and expected traffic. Avoid choosing a cloud vendor before those requirements are known. |

## Security and dependency tools

- [ ] Enable secret scanning and dependency alerts in the repository host.
- [ ] Use automated dependency update review (for example, Dependabot) rather than blindly accepting every update.
- [ ] Run static analysis and platform permission review for app dependencies.
- [ ] Keep authentication, authorization, rate limiting, and server-side validation in the API; the mobile client is not a trusted authority.
- [ ] Store payment credentials with a payment provider; do not store raw card details in the app database.
- [ ] Define backup encryption, restore checks, and production access controls.
- [ ] Minimize personal and behavioral data in logs and analytics events.

## Suggested implementation sequence

1. **Design the flow:** Figma wireframes for category selection, card, details, cart, checkout, and failure/empty states.
2. **Prove the desktop setup:** Flutter/Dart app runs on an Android emulator and a physical Android device from Windows.
3. **Build a vertical slice:** category -> eligible product cards -> left/right action -> cart -> test checkout/order confirmation.
4. **Create backend records:** PostgreSQL schema and FastAPI endpoints for catalogue, exposure/action events, cart, and orders.
5. **Add a recommendation baseline:** category/inventory filters, content similarity and simple popularity/conversion signals, plus session updates.
6. **Instrument purchases:** join impressions to cart actions and eventual order lines; check event quality before model complexity.
7. **Add CI and observability:** Android build and backend deployment checks, crash reporting, structured logs, database backups.
8. **Prepare iOS:** obtain Mac/Xcode or macOS build service, validate plugins, test on iPhone, and set up signing and store distribution.
9. **Evaluate:** use a baseline and purchase-focused experiment metrics before tuning the ranker.

## Official setup references

- [Flutter install and setup](https://docs.flutter.dev/install)
- [Flutter supported platforms](https://docs.flutter.dev/reference/supported-platforms)
- [Flutter FAQ: supported development platforms](https://docs.flutter.dev/resources/faq)
- [Flutter iOS setup](https://docs.flutter.dev/platform-integration/ios/setup)
- [Android Studio](https://developer.android.com/studio) and [Android Emulator](https://developer.android.com/studio/run/emulator)
- [React Native environment setup](https://reactnative.dev/docs/set-up-your-environment) and [Expo iOS simulator notes](https://docs.expo.dev/workflow/ios-simulator/)
- [FastAPI documentation](https://fastapi.tiangolo.com/)
- [PostgreSQL documentation](https://www.postgresql.org/docs/)
- [GitHub Actions runner selection](https://docs.github.com/en/actions/how-tos/write-workflows/choose-where-workflows-run/choose-the-runner-for-a-job)
