"""HeelPlan: course planning for UNC Chapel Hill students.

Package layout (see docs/architecture.md):

- ``common``         shared value types (Grade, Term, course IDs)
- ``catalog``        courses, sections, search
- ``prerequisites``  AND/OR prerequisite trees and the course dependency graph
- ``requirements``   degree programs and requirement evaluation
- ``planning``       multi-semester plan generation and validation
- ``scheduling``     weekly schedule conflict detection and the schedule builder
- ``enrollment``     seat/waitlist snapshots, change detection, watchlists, insights
- ``ingest``         loading data from files (later: databases, external sources)
- ``api``            FastAPI HTTP layer: the only package that knows about HTTP
"""

__version__ = "0.11.0"
