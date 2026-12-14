/*
 * GENERATED from the team's pipeline by an export script; do not edit by hand.
 * - DEMO_PLAN: the official evaluation run's plan-01 (eval/results.json), real Gemini output,
 *   re-checked with the current review rules.
 * - DEMO_EVIDENCE: passages split from eval/fixtures/libraries/riley by the pipeline; which
 *   passages each requirement retrieved is from the same run. Scores are illustrative.
 * - DEMO_REQUIREMENTS / DEMO_POSTING: eval/fixtures (northwind-backend).
 */
import type { EvidenceReport, PortfolioPlan, Requirement } from '../types';

export const DEMO_POSTING: string = "Northwind Freight (fictional): Backend Software Engineering Intern, summer 2027\n\nNorthwind Freight moves packages between warehouses. You will join the team that\nruns our shipment-tracking platform.\n\nWhat you will do\n- Build REST APIs in Python for our shipment-tracking platform.\n- Work with relational databases and SQL.\n- Write automated tests for the code you ship.\n- Work in a team that uses code review.\n\nNice to have\n- Experience packaging services with Docker.\n- Understanding of distributed systems concepts such as replication and consensus.\n- Experience deploying services on Kubernetes.\n\nApplicants must be authorized to work in the United States.\n";

export const DEMO_REQUIREMENTS: Requirement[] = [
  {
    "requirement_id": "R1",
    "text": "Build REST APIs in Python",
    "priority": "required",
    "category": "other",
    "shown_by_projects": true,
    "posting_quote": "Build REST APIs in Python",
    "status": "confirmed",
    "edited": false,
    "looks_like_instruction": false
  },
  {
    "requirement_id": "R2",
    "text": "Work with relational databases and SQL",
    "priority": "required",
    "category": "other",
    "shown_by_projects": true,
    "posting_quote": "Work with relational databases and SQL",
    "status": "confirmed",
    "edited": false,
    "looks_like_instruction": false
  },
  {
    "requirement_id": "R3",
    "text": "Write automated tests for the code you ship",
    "priority": "required",
    "category": "other",
    "shown_by_projects": true,
    "posting_quote": "Write automated tests for the code you ship",
    "status": "confirmed",
    "edited": false,
    "looks_like_instruction": false
  },
  {
    "requirement_id": "R4",
    "text": "Work in a team that uses code review",
    "priority": "required",
    "category": "other",
    "shown_by_projects": true,
    "posting_quote": "Work in a team that uses code review",
    "status": "confirmed",
    "edited": false,
    "looks_like_instruction": false
  },
  {
    "requirement_id": "R5",
    "text": "Package services with Docker",
    "priority": "preferred",
    "category": "other",
    "shown_by_projects": true,
    "posting_quote": "Experience packaging services with Docker",
    "status": "confirmed",
    "edited": false,
    "looks_like_instruction": false
  },
  {
    "requirement_id": "R6",
    "text": "Understand distributed systems concepts such as replication and consensus",
    "priority": "preferred",
    "category": "other",
    "shown_by_projects": true,
    "posting_quote": "Understanding of distributed systems concepts such as replication and consensus",
    "status": "confirmed",
    "edited": false,
    "looks_like_instruction": false
  },
  {
    "requirement_id": "R7",
    "text": "Deploy services on Kubernetes",
    "priority": "preferred",
    "category": "other",
    "shown_by_projects": true,
    "posting_quote": "Experience deploying services on Kubernetes",
    "status": "confirmed",
    "edited": false,
    "looks_like_instruction": false
  },
  {
    "requirement_id": "R8",
    "text": "Be authorized to work in the United States",
    "priority": "required",
    "category": "other",
    "shown_by_projects": false,
    "posting_quote": "authorized to work in the United States",
    "status": "not_applicable",
    "edited": false,
    "looks_like_instruction": false
  }
];

export const DEMO_EVIDENCE: EvidenceReport = {
  "items": [
    {
      "requirement": {
        "requirement_id": "R1",
        "text": "Build REST APIs in Python",
        "priority": "required",
        "category": "other",
        "shown_by_projects": true,
        "posting_quote": "Build REST APIs in Python",
        "status": "confirmed",
        "edited": false,
        "looks_like_instruction": false
      },
      "passages": [
        {
          "passage": {
            "source_id": "cp-readme@v1#03",
            "project_id": "course-planner",
            "document_id": "cp-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "My role",
            "page": null,
            "start_line": 15,
            "end_line": 18,
            "text": "I designed and implemented the /enroll and /waitlist endpoints in FastAPI,\nincluding the SQL queries that check seat limits and prerequisites. I also wrote\nthe pytest suite for those rules. My teammates built course search and the web\nclient."
          },
          "score": 0.81,
          "weak": false
        },
        {
          "passage": {
            "source_id": "cp-readme@v1#01",
            "project_id": "course-planner",
            "document_id": "cp-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Course Planner API",
            "page": null,
            "start_line": 3,
            "end_line": 5,
            "text": "A REST API that helps students plan a semester: search courses, check seats,\nenroll and join a waitlist. Built for a software engineering course by a team\nof three over six weeks."
          },
          "score": 0.77,
          "weak": false
        },
        {
          "passage": {
            "source_id": "cp-readme@v1#02",
            "project_id": "course-planner",
            "document_id": "cp-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Technology choices",
            "page": null,
            "start_line": 9,
            "end_line": 11,
            "text": "We chose FastAPI and Python because the request models doubled as documentation\nfor the web client. MySQL holds courses, sections and enrollments. Everything\nruns in Docker Compose on our laptops; we did not deploy it."
          },
          "score": 0.73,
          "weak": false
        },
        {
          "passage": {
            "source_id": "cp-readme@v1#06",
            "project_id": "course-planner",
            "document_id": "cp-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "How to run",
            "page": null,
            "start_line": 32,
            "end_line": 32,
            "text": "Run `docker compose up`, then open the API documentation page."
          },
          "score": 0.69,
          "weak": false
        },
        {
          "passage": {
            "source_id": "de-readme@v1#03",
            "project_id": "dorm-energy",
            "document_id": "de-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Technology choices",
            "page": null,
            "start_line": 13,
            "end_line": 14,
            "text": "Python for cleaning, PostgreSQL for storage and a charting library for the web\npage."
          },
          "score": 0.65,
          "weak": false
        }
      ],
      "related_facts": [
        {
          "fact_id": "cp-requirements@v1!fastapi",
          "project_id": "course-planner",
          "text": "requirements.txt, line 1, declares the dependency fastapi ==0.115.0",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "cp-requirements@v1!sqlalchemy",
          "project_id": "course-planner",
          "text": "requirements.txt, line 2, declares the dependency sqlalchemy ==2.0.36",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "cp-requirements@v1!pymysql",
          "project_id": "course-planner",
          "text": "requirements.txt, line 3, declares the dependency pymysql ==1.1.1",
          "evidence_label": "code-observed"
        }
      ],
      "unmentioned": []
    },
    {
      "requirement": {
        "requirement_id": "R2",
        "text": "Work with relational databases and SQL",
        "priority": "required",
        "category": "other",
        "shown_by_projects": true,
        "posting_quote": "Work with relational databases and SQL",
        "status": "confirmed",
        "edited": false,
        "looks_like_instruction": false
      },
      "passages": [
        {
          "passage": {
            "source_id": "cp-readme@v1#03",
            "project_id": "course-planner",
            "document_id": "cp-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "My role",
            "page": null,
            "start_line": 15,
            "end_line": 18,
            "text": "I designed and implemented the /enroll and /waitlist endpoints in FastAPI,\nincluding the SQL queries that check seat limits and prerequisites. I also wrote\nthe pytest suite for those rules. My teammates built course search and the web\nclient."
          },
          "score": 0.81,
          "weak": false
        },
        {
          "passage": {
            "source_id": "cp-design@v1#01",
            "project_id": "course-planner",
            "document_id": "cp-design",
            "document_version": 1,
            "document_kind": "report",
            "path": "docs/design.md",
            "section": "Schema",
            "page": null,
            "start_line": 5,
            "end_line": 7,
            "text": "The three of us designed the courses, sections and enrollments tables together\nin week 2, then reviewed the schema with the TA. Each enrollment row references\none section and one student, with a unique key on the pair."
          },
          "score": 0.77,
          "weak": false
        },
        {
          "passage": {
            "source_id": "cp-design@v1#02",
            "project_id": "course-planner",
            "document_id": "cp-design",
            "document_version": 1,
            "document_kind": "report",
            "path": "docs/design.md",
            "section": "Seat limits",
            "page": null,
            "start_line": 11,
            "end_line": 13,
            "text": "I wrote the transaction that enforces seat limits. The enroll endpoint locks the\nsection row, counts active enrollments and rejects the request when the section\nis full."
          },
          "score": 0.73,
          "weak": false
        },
        {
          "passage": {
            "source_id": "de-readme@v1#02",
            "project_id": "dorm-energy",
            "document_id": "de-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Data",
            "page": null,
            "start_line": 8,
            "end_line": 9,
            "text": "The data office gave our class an export of meter readings. Readings are stored\nin PostgreSQL and queried with SQL by building and by hour."
          },
          "score": 0.69,
          "weak": false
        },
        {
          "passage": {
            "source_id": "de-readme@v1#03",
            "project_id": "dorm-energy",
            "document_id": "de-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Technology choices",
            "page": null,
            "start_line": 13,
            "end_line": 14,
            "text": "Python for cleaning, PostgreSQL for storage and a charting library for the web\npage."
          },
          "score": 0.65,
          "weak": false
        }
      ],
      "related_facts": [
        {
          "fact_id": "cp-requirements@v1!sqlalchemy",
          "project_id": "course-planner",
          "text": "requirements.txt, line 2, declares the dependency sqlalchemy ==2.0.36",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "cp-requirements@v1!pymysql",
          "project_id": "course-planner",
          "text": "requirements.txt, line 3, declares the dependency pymysql ==1.1.1",
          "evidence_label": "code-observed"
        }
      ],
      "unmentioned": []
    },
    {
      "requirement": {
        "requirement_id": "R3",
        "text": "Write automated tests for the code you ship",
        "priority": "required",
        "category": "other",
        "shown_by_projects": true,
        "posting_quote": "Write automated tests for the code you ship",
        "status": "confirmed",
        "edited": false,
        "looks_like_instruction": false
      },
      "passages": [
        {
          "passage": {
            "source_id": "cp-testreport@v1#01",
            "project_id": "course-planner",
            "document_id": "cp-testreport",
            "document_version": 1,
            "document_kind": "report",
            "path": "docs/test-report.md",
            "section": "Coverage",
            "page": null,
            "start_line": 5,
            "end_line": 6,
            "text": "I wrote 42 pytest tests for the enrollment rules: seat limits, prerequisites and\nwaitlist order. Our GitLab CI ran the whole suite on every merge request."
          },
          "score": 0.81,
          "weak": false
        }
      ],
      "related_facts": [
        {
          "fact_id": "cp-requirements@v1!pytest",
          "project_id": "course-planner",
          "text": "requirements.txt, line 4, declares the dependency pytest ==8.3.3",
          "evidence_label": "code-observed"
        }
      ],
      "unmentioned": []
    },
    {
      "requirement": {
        "requirement_id": "R4",
        "text": "Work in a team that uses code review",
        "priority": "required",
        "category": "other",
        "shown_by_projects": true,
        "posting_quote": "Work in a team that uses code review",
        "status": "confirmed",
        "edited": false,
        "looks_like_instruction": false
      },
      "passages": [
        {
          "passage": {
            "source_id": "cp-readme@v1#04",
            "project_id": "course-planner",
            "document_id": "cp-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Team process",
            "page": null,
            "start_line": 22,
            "end_line": 23,
            "text": "We planned in weekly meetings. Every merge request needed one code review and\napproval from a teammate before it could be merged."
          },
          "score": 0.81,
          "weak": false
        },
        {
          "passage": {
            "source_id": "cp-testreport@v1#01",
            "project_id": "course-planner",
            "document_id": "cp-testreport",
            "document_version": 1,
            "document_kind": "report",
            "path": "docs/test-report.md",
            "section": "Coverage",
            "page": null,
            "start_line": 5,
            "end_line": 6,
            "text": "I wrote 42 pytest tests for the enrollment rules: seat limits, prerequisites and\nwaitlist order. Our GitLab CI ran the whole suite on every merge request."
          },
          "score": 0.77,
          "weak": false
        },
        {
          "passage": {
            "source_id": "rk-readme@v1#03",
            "project_id": "raft-kv",
            "document_id": "rk-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "My role",
            "page": null,
            "start_line": 13,
            "end_line": 14,
            "text": "I implemented leader election and log replication in Go. My partner implemented\nsnapshotting. We debugged the failure tests together."
          },
          "score": 0.73,
          "weak": false
        }
      ],
      "related_facts": [],
      "unmentioned": []
    },
    {
      "requirement": {
        "requirement_id": "R5",
        "text": "Package services with Docker",
        "priority": "preferred",
        "category": "other",
        "shown_by_projects": true,
        "posting_quote": "Experience packaging services with Docker",
        "status": "confirmed",
        "edited": false,
        "looks_like_instruction": false
      },
      "passages": [
        {
          "passage": {
            "source_id": "br-readme@v1#03",
            "project_id": "bike-rack-map",
            "document_id": "br-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Technology choices",
            "page": null,
            "start_line": 15,
            "end_line": 17,
            "text": "React with Leaflet for the map. The API is a small Node service that reads the\nCSV and returns the racks near a point. I packaged both services as Docker\ncontainers so that a classmate could start the project with one command."
          },
          "score": 0.81,
          "weak": false
        },
        {
          "passage": {
            "source_id": "br-readme@v1#01",
            "project_id": "bike-rack-map",
            "document_id": "br-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "About",
            "page": null,
            "start_line": 5,
            "end_line": 6,
            "text": "A solo project: a React and TypeScript map of 120 bike racks on campus. The web\napp and its small API both start with Docker Compose."
          },
          "score": 0.77,
          "weak": false
        },
        {
          "passage": {
            "source_id": "br-readme@v1#04",
            "project_id": "bike-rack-map",
            "document_id": "br-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "How to run",
            "page": null,
            "start_line": 21,
            "end_line": 21,
            "text": "Run `docker compose up`."
          },
          "score": 0.73,
          "weak": false
        },
        {
          "passage": {
            "source_id": "cp-readme@v1#02",
            "project_id": "course-planner",
            "document_id": "cp-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Technology choices",
            "page": null,
            "start_line": 9,
            "end_line": 11,
            "text": "We chose FastAPI and Python because the request models doubled as documentation\nfor the web client. MySQL holds courses, sections and enrollments. Everything\nruns in Docker Compose on our laptops; we did not deploy it."
          },
          "score": 0.69,
          "weak": false
        },
        {
          "passage": {
            "source_id": "cp-readme@v1#06",
            "project_id": "course-planner",
            "document_id": "cp-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "How to run",
            "page": null,
            "start_line": 32,
            "end_line": 32,
            "text": "Run `docker compose up`, then open the API documentation page."
          },
          "score": 0.65,
          "weak": false
        }
      ],
      "related_facts": [
        {
          "fact_id": "br-compose@v1!web",
          "project_id": "bike-rack-map",
          "text": "docker-compose.yml, line 2, declares the service web",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "br-compose@v1!api",
          "project_id": "bike-rack-map",
          "text": "docker-compose.yml, line 6, declares the service api",
          "evidence_label": "code-observed"
        }
      ],
      "unmentioned": []
    },
    {
      "requirement": {
        "requirement_id": "R6",
        "text": "Understand distributed systems concepts such as replication and consensus",
        "priority": "preferred",
        "category": "other",
        "shown_by_projects": true,
        "posting_quote": "Understanding of distributed systems concepts such as replication and consensus",
        "status": "confirmed",
        "edited": false,
        "looks_like_instruction": false
      },
      "passages": [
        {
          "passage": {
            "source_id": "rk-report@v1#03",
            "project_id": "raft-kv",
            "document_id": "rk-report",
            "document_version": 1,
            "document_kind": "report",
            "path": "final-report.pdf",
            "section": "Implementation",
            "page": 2,
            "start_line": 9,
            "end_line": 11,
            "text": "My part was leader election and log replication; my partner implemented\nsnapshotting. Leader election uses randomized timeouts between 150 and 300\nmilliseconds, so two servers rarely start an election at the same time."
          },
          "score": 0.81,
          "weak": false
        },
        {
          "passage": {
            "source_id": "rk-readme@v1#01",
            "project_id": "raft-kv",
            "document_id": "rk-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Raft Key-Value Store",
            "page": null,
            "start_line": 3,
            "end_line": 4,
            "text": "A Raft-based replicated key-value store written in Go for a distributed systems\ncourse. Two students worked on it."
          },
          "score": 0.77,
          "weak": false
        },
        {
          "passage": {
            "source_id": "rk-readme@v1#02",
            "project_id": "raft-kv",
            "document_id": "rk-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Purpose",
            "page": null,
            "start_line": 8,
            "end_line": 9,
            "text": "The project shows how replication and consensus keep data available when a\nserver fails."
          },
          "score": 0.73,
          "weak": false
        },
        {
          "passage": {
            "source_id": "rk-readme@v1#03",
            "project_id": "raft-kv",
            "document_id": "rk-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "My role",
            "page": null,
            "start_line": 13,
            "end_line": 14,
            "text": "I implemented leader election and log replication in Go. My partner implemented\nsnapshotting. We debugged the failure tests together."
          },
          "score": 0.69,
          "weak": false
        },
        {
          "passage": {
            "source_id": "rk-report@v1#02",
            "project_id": "raft-kv",
            "document_id": "rk-report",
            "document_version": 1,
            "document_kind": "report",
            "path": "final-report.pdf",
            "section": "Overview",
            "page": 1,
            "start_line": 5,
            "end_line": 6,
            "text": "The system replicates a key-value store across a small cluster of servers. A\nclient can read and write while one server is down."
          },
          "score": 0.65,
          "weak": false
        }
      ],
      "related_facts": [],
      "unmentioned": []
    },
    {
      "requirement": {
        "requirement_id": "R7",
        "text": "Deploy services on Kubernetes",
        "priority": "preferred",
        "category": "other",
        "shown_by_projects": true,
        "posting_quote": "Experience deploying services on Kubernetes",
        "status": "confirmed",
        "edited": false,
        "looks_like_instruction": false
      },
      "passages": [
        {
          "passage": {
            "source_id": "br-readme@v1#03",
            "project_id": "bike-rack-map",
            "document_id": "br-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "Technology choices",
            "page": null,
            "start_line": 15,
            "end_line": 17,
            "text": "React with Leaflet for the map. The API is a small Node service that reads the\nCSV and returns the racks near a point. I packaged both services as Docker\ncontainers so that a classmate could start the project with one command."
          },
          "score": 0.58,
          "weak": true
        },
        {
          "passage": {
            "source_id": "br-readme@v1#04",
            "project_id": "bike-rack-map",
            "document_id": "br-readme",
            "document_version": 1,
            "document_kind": "readme",
            "path": "README.md",
            "section": "How to run",
            "page": null,
            "start_line": 21,
            "end_line": 21,
            "text": "Run `docker compose up`."
          },
          "score": 0.55,
          "weak": true
        }
      ],
      "related_facts": [],
      "unmentioned": [
        "Kubernetes"
      ]
    }
  ],
  "top_k": 5,
  "min_score": 0.603,
  "min_score_source": "calibrated on the evaluation set",
  "embedding_model": "gemini-embedding-001",
  "real_model": true
};

export const DEMO_PLAN: PortfolioPlan = {
  "student_id": "riley",
  "limits": {
    "max_projects": 3,
    "max_highlights_per_project": 3,
    "max_highlight_chars": 240,
    "max_angle_chars": 110,
    "min_quote_chars": 15,
    "max_quote_chars": 400,
    "max_citations_per_highlight": 3,
    "max_facts_per_project": 6
  },
  "projects": [
    {
      "position": 1,
      "project_id": "course-planner",
      "name": "Course Planner API",
      "angle": "Shows REST API design in Python, relational databases, automated tests, and code reviews.",
      "angle_source": "model",
      "highlights": [
        {
          "highlight_id": "H1",
          "text": "Designed and implemented the /enroll and /waitlist endpoints in FastAPI, including the SQL queries that check seat limits and prerequisites.",
          "requirement_ids": [
            "R1"
          ],
          "attribution": "personal",
          "contribution_id": "cp-endpoints",
          "evidence_label": "self-reported",
          "citations": [
            {
              "source_id": "cp-readme@v1#03",
              "document_id": "cp-readme",
              "document_version": 1,
              "document_sha256": "b1d622f80094168aa7c62780730116cad8bbcbcbeaf584f24e29d275ea7785f6",
              "path": "README.md",
              "section": "My role",
              "page": null,
              "start_line": 15,
              "end_line": 16,
              "start_char": 458,
              "end_char": 600,
              "quote": "I designed and implemented the /enroll and /waitlist endpoints in FastAPI,\nincluding the SQL queries that check seat limits and prerequisites.",
              "match": "whitespace"
            }
          ],
          "review_flags": [
            {
              "code": "CHECK_REQUIREMENT",
              "message": "Shares no words with R1 (Build REST APIs in Python). Check that it really shows this."
            }
          ],
          "confirmed_by_student": false,
          "needs_review": true
        },
        {
          "highlight_id": "H2",
          "text": "Wrote 42 pytest tests for the enrollment rules: seat limits, prerequisites and waitlist order.",
          "requirement_ids": [
            "R3"
          ],
          "attribution": "personal",
          "contribution_id": "cp-tests",
          "evidence_label": "self-reported",
          "citations": [
            {
              "source_id": "cp-testreport@v1#01",
              "document_id": "cp-testreport",
              "document_version": 1,
              "document_sha256": "c9e64ca033e4fd360404b2df01c90f9053d1061913c2fff22bb28851774f490f",
              "path": "docs/test-report.md",
              "section": "Coverage",
              "page": null,
              "start_line": 5,
              "end_line": 6,
              "start_char": 28,
              "end_char": 124,
              "quote": "I wrote 42 pytest tests for the enrollment rules: seat limits, prerequisites and\nwaitlist order.",
              "match": "whitespace"
            }
          ],
          "review_flags": [],
          "confirmed_by_student": false,
          "needs_review": false
        },
        {
          "highlight_id": "H3",
          "text": "With my team, every merge request needed one code review and approval from a teammate before it could be merged.",
          "requirement_ids": [
            "R4"
          ],
          "attribution": "team",
          "contribution_id": null,
          "evidence_label": "self-reported",
          "citations": [
            {
              "source_id": "cp-readme@v1#04",
              "document_id": "cp-readme",
              "document_version": 1,
              "document_sha256": "b1d622f80094168aa7c62780730116cad8bbcbcbeaf584f24e29d275ea7785f6",
              "path": "README.md",
              "section": "Team process",
              "page": null,
              "start_line": 22,
              "end_line": 23,
              "start_char": 750,
              "end_char": 848,
              "quote": "Every merge request needed one code review and\napproval from a teammate before it could be merged.",
              "match": "whitespace"
            }
          ],
          "review_flags": [],
          "confirmed_by_student": false,
          "needs_review": false
        }
      ],
      "facts": [
        {
          "fact_id": "cp-requirements@v1!fastapi",
          "text": "requirements.txt, line 1, declares the dependency fastapi ==0.115.0",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "cp-requirements@v1!sqlalchemy",
          "text": "requirements.txt, line 2, declares the dependency sqlalchemy ==2.0.36",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "cp-requirements@v1!pymysql",
          "text": "requirements.txt, line 3, declares the dependency pymysql ==1.1.1",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "cp-requirements@v1!pytest",
          "text": "requirements.txt, line 4, declares the dependency pytest ==8.3.3",
          "evidence_label": "code-observed"
        }
      ]
    },
    {
      "position": 2,
      "project_id": "raft-kv",
      "name": "Raft Key-Value Store",
      "angle": "Shows distributed systems concepts such as leader election and log replication.",
      "angle_source": "model",
      "highlights": [
        {
          "highlight_id": "H4",
          "text": "My part was leader election and log replication; my partner implemented snapshotting. Leader election uses randomized timeouts between 150 and 300 milliseconds, so two servers rarely start an election at the same time.",
          "requirement_ids": [
            "R6"
          ],
          "attribution": "personal",
          "contribution_id": "rk-election",
          "evidence_label": "self-reported",
          "citations": [
            {
              "source_id": "rk-report@v1#03",
              "document_id": "rk-report",
              "document_version": 1,
              "document_sha256": "b2bde321642334da42f913662ad3e09b0f986cea0f091f11764dab794339388b",
              "path": "final-report.pdf",
              "section": "Implementation",
              "page": 2,
              "start_line": 9,
              "end_line": 11,
              "start_char": 198,
              "end_char": 416,
              "quote": "My part was leader election and log replication; my partner implemented\nsnapshotting. Leader election uses randomized timeouts between 150 and 300\nmilliseconds, so two servers rarely start an election at the same time.",
              "match": "whitespace"
            }
          ],
          "review_flags": [],
          "confirmed_by_student": false,
          "needs_review": false
        }
      ],
      "facts": [
        {
          "fact_id": "rk-gomod@v1!Go",
          "text": "go.mod, line 3, declares the runtime Go 1.22",
          "evidence_label": "code-observed"
        }
      ]
    },
    {
      "position": 3,
      "project_id": "bike-rack-map",
      "name": "Campus Bike Rack Map",
      "angle": "Shows packaging services with Docker.",
      "angle_source": "model",
      "highlights": [
        {
          "highlight_id": "H5",
          "text": "Packaged both services as Docker containers so that a classmate could start the project with one command.",
          "requirement_ids": [
            "R5"
          ],
          "attribution": "personal",
          "contribution_id": null,
          "evidence_label": "self-reported",
          "citations": [
            {
              "source_id": "br-readme@v1#03",
              "document_id": "br-readme",
              "document_version": 1,
              "document_sha256": "9b9c4f60ac47a020b100973bd4de3ac78fd9eb6f2aba5227934577911f5bf8dc",
              "path": "README.md",
              "section": "Technology choices",
              "page": null,
              "start_line": 16,
              "end_line": 17,
              "start_char": 435,
              "end_char": 542,
              "quote": "I packaged both services as Docker\ncontainers so that a classmate could start the project with one command.",
              "match": "whitespace"
            }
          ],
          "review_flags": [],
          "confirmed_by_student": false,
          "needs_review": false
        }
      ],
      "facts": [
        {
          "fact_id": "br-package@v1!leaflet",
          "text": "package.json, line 5, declares the dependency leaflet ^1.9.4",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "br-package@v1!react",
          "text": "package.json, line 6, declares the dependency react ^18.3.1",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "br-package@v1!typescript",
          "text": "package.json, line 9, declares the dependency typescript ^5.6.3",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "br-compose@v1!web",
          "text": "docker-compose.yml, line 2, declares the service web",
          "evidence_label": "code-observed"
        },
        {
          "fact_id": "br-compose@v1!api",
          "text": "docker-compose.yml, line 6, declares the service api",
          "evidence_label": "code-observed"
        }
      ]
    }
  ],
  "excluded_projects": [
    {
      "project_id": "dorm-energy",
      "name": "Dorm Energy Dashboard",
      "code": "NO_OWN_PART_MARKED",
      "reason": "Team project with no part marked Mine. Mark your part to make it eligible."
    },
    {
      "project_id": "study-group-bot",
      "name": "Study Group Bot",
      "code": "NO_EVIDENCE",
      "reason": "No passage from this project was retrieved for the confirmed requirements."
    }
  ],
  "coverage": [
    {
      "requirement_id": "R1",
      "text": "Build REST APIs in Python",
      "priority": "required",
      "status": "needs_review",
      "message": "H1 may show this. Read the source and confirm it before it counts.",
      "highlight_ids": [
        "H1"
      ],
      "candidate_source_ids": [
        "cp-readme@v1#01",
        "cp-readme@v1#02",
        "cp-readme@v1#03",
        "cp-readme@v1#06",
        "de-readme@v1#03"
      ]
    },
    {
      "requirement_id": "R2",
      "text": "Work with relational databases and SQL",
      "priority": "required",
      "status": "evidence_not_used",
      "message": "Passages were retrieved, but no accepted highlight uses them.",
      "highlight_ids": [],
      "candidate_source_ids": [
        "cp-design@v1#01",
        "cp-design@v1#02",
        "cp-readme@v1#03",
        "de-readme@v1#02",
        "de-readme@v1#03"
      ]
    },
    {
      "requirement_id": "R3",
      "text": "Write automated tests for the code you ship",
      "priority": "required",
      "status": "covered",
      "message": "Supported by H2.",
      "highlight_ids": [
        "H2"
      ],
      "candidate_source_ids": [
        "cp-testreport@v1#01"
      ]
    },
    {
      "requirement_id": "R4",
      "text": "Work in a team that uses code review",
      "priority": "required",
      "status": "covered",
      "message": "Supported by H3.",
      "highlight_ids": [
        "H3"
      ],
      "candidate_source_ids": [
        "cp-readme@v1#04",
        "cp-testreport@v1#01",
        "rk-readme@v1#03"
      ]
    },
    {
      "requirement_id": "R5",
      "text": "Package services with Docker",
      "priority": "preferred",
      "status": "covered",
      "message": "Supported by H5.",
      "highlight_ids": [
        "H5"
      ],
      "candidate_source_ids": [
        "br-readme@v1#01",
        "br-readme@v1#03",
        "br-readme@v1#04",
        "cp-readme@v1#02",
        "cp-readme@v1#06"
      ]
    },
    {
      "requirement_id": "R6",
      "text": "Understand distributed systems concepts such as replication and consensus",
      "priority": "preferred",
      "status": "covered",
      "message": "Supported by H4.",
      "highlight_ids": [
        "H4"
      ],
      "candidate_source_ids": [
        "rk-readme@v1#01",
        "rk-readme@v1#02",
        "rk-readme@v1#03",
        "rk-report@v1#02",
        "rk-report@v1#03"
      ]
    },
    {
      "requirement_id": "R7",
      "text": "Deploy services on Kubernetes",
      "priority": "preferred",
      "status": "gap",
      "message": "Passages were retrieved, but none of those projects mentions Kubernetes. This describes the uploaded materials, not your skills. If you have done this, add a document that describes it, or mark the requirement as not applicable.",
      "highlight_ids": [],
      "candidate_source_ids": [
        "br-readme@v1#03",
        "br-readme@v1#04"
      ]
    },
    {
      "requirement_id": "R8",
      "text": "Be authorized to work in the United States",
      "priority": "required",
      "status": "not_applicable",
      "message": "Not applicable to this portfolio.",
      "highlight_ids": [],
      "candidate_source_ids": []
    }
  ],
  "rejected_highlights": [
    {
      "project_id": "course-planner",
      "text": "I designed and implemented the /enroll and /waitlist endpoints in FastAPI, including the SQL queries that check seat limits and prerequisites.",
      "issues": [
        {
          "code": "DUPLICATE_HIGHLIGHT",
          "message": "The same highlight is already listed."
        }
      ],
      "evidence_label": "unsupported"
    }
  ],
  "notices": [
    {
      "code": "HIGHLIGHTS_DROPPED",
      "message": "The model proposed 6 highlights. 5 passed the checks and 1 were dropped."
    },
    {
      "code": "TEAM_HIGHLIGHTS",
      "message": "1 highlight(s) describe shared team work."
    },
    {
      "code": "NEEDS_REVIEW",
      "message": "1 highlight(s) do not count as support until you have read the source and confirmed them."
    }
  ],
  "run": {
    "generation_model": "gemini-3.5-flash-lite",
    "embedding_model": "gemini-embedding-001",
    "real_model": true,
    "prompt_version": "2026-11-29.3",
    "model_version": "gemini-3.5-flash-lite",
    "input_tokens": 3031,
    "output_tokens": 1156,
    "duration_ms": 3448,
    "attempts": [
      {
        "attempt": 1,
        "schema_valid": true,
        "proposed": 6,
        "accepted": 5,
        "proposed_citations": 6,
        "valid_citations": 6,
        "problems": [],
        "dropped": [
          "I designed and implemented the /enroll and /waitlist endpoints in FastAPI, including the SQL queries that check seat limits and prerequisites. [DUPLICATE_HIGHLIGHT]"
        ]
      }
    ]
  }
};
