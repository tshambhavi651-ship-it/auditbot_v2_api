# AuditBot — REST API Contract
**Base URL:** `http://localhost:5050/api`
**Auth:** JWT Bearer token in `Authorization: Bearer <token>` header
**Content-Type:** `application/json` on all POST/PUT/PATCH requests
**CORS:** All origins allowed (restrict in production)

---

## Authentication Flow

```
Angular                         Flask API
  │                                │
  │  POST /api/auth/login          │
  │  { username, password }  ───►  │  Returns access_token + refresh_token
  │  ◄─── { access_token,          │
  │         refresh_token,         │
  │         user: {id,role} }      │
  │                                │
  │  GET /api/controls             │
  │  Authorization: Bearer <at> ──►│  Returns data
  │                                │
  │  (access_token expires 8h)     │
  │  POST /api/auth/refresh        │
  │  Authorization: Bearer <rt> ──►│  Returns new access_token
  │                                │
  │  POST /api/auth/logout         │
  │  Authorization: Bearer <at> ──►│  Revokes token
```

**Store tokens in memory (not localStorage) in Angular.**
Use an HTTP interceptor to attach the token to every request.

---

## Error Response Shape
All errors follow this shape:
```json
{ "error": "Human readable message", "code": "MACHINE_CODE" }
```

| HTTP | code | Meaning |
|------|------|---------|
| 400 | — | Bad request / missing fields |
| 401 | TOKEN_MISSING | No Authorization header |
| 401 | TOKEN_EXPIRED | Token has expired |
| 401 | TOKEN_INVALID | Token is malformed |
| 401 | TOKEN_REVOKED | Token was logged out |
| 403 | FORBIDDEN | User role not permitted |
| 404 | — | Resource not found |
| 500 | — | Server error |

---

## Roles
| Role | Permissions |
|------|-------------|
| `admin` | Everything |
| `auditor` | Pipeline, controls, reports (no user management) |
| `viewer` | GET only on controls and reports |

---

## Endpoints

---

### AUTH

#### `POST /api/auth/login`
No token required.

**Request**
```json
{ "username": "auditor", "password": "audit123" }
```

**200 Response**
```json
{
  "access_token":  "eyJhbGci...",
  "refresh_token": "eyJhbGci...",
  "user": {
    "id":       "usr-002",
    "username": "auditor",
    "role":     "auditor"
  }
}
```
**401** — `{ "error": "Invalid credentials" }`

---

#### `POST /api/auth/refresh`
Header: `Authorization: Bearer <refresh_token>`

**200 Response**
```json
{ "access_token": "eyJhbGci..." }
```

---

#### `POST /api/auth/logout`
Header: `Authorization: Bearer <access_token>`
Body: _(empty)_

**200 Response**
```json
{ "message": "Logged out successfully" }
```

---

#### `GET /api/auth/me`
Header: `Authorization: Bearer <access_token>`

**200 Response**
```json
{ "id": "usr-002", "role": "auditor" }
```

---

### USERS  _(admin only)_

#### `GET /api/users`
**200 Response**
```json
{
  "users": [
    { "id": "usr-001", "username": "admin",   "role": "admin",   "active": true },
    { "id": "usr-002", "username": "auditor", "role": "auditor", "active": true },
    { "id": "usr-003", "username": "viewer",  "role": "viewer",  "active": true }
  ]
}
```

---

#### `POST /api/users`
**Request**
```json
{ "username": "john", "password": "secure123", "role": "auditor" }
```
`role` must be one of: `admin` | `auditor` | `viewer`

**201 Response**
```json
{ "user": { "id": "usr-a1b2c3d4", "username": "john", "role": "auditor" } }
```
**400** — username taken, invalid role, or password too short

---

#### `DELETE /api/users/<username>`
Deactivates (soft delete) the user.

**200** — `{ "message": "User 'john' deactivated" }`
**404** — `{ "error": "User not found" }`

---

#### `PATCH /api/users/<username>/password`
**Request**
```json
{ "new_password": "newpassword123" }
```
**200** — `{ "message": "Password updated" }`

---

### CONTROLS  _(viewer: GET only, auditor+admin: full CRUD)_

#### `GET /api/controls`
**Query params (all optional)**
| Param | Example | Effect |
|-------|---------|--------|
| `framework` | `SOC2` | Filter by framework |
| `cloud` | `Azure` | Filter by cloud provider |
| `domain` | `Encryption` | Filter by domain |

**200 Response**
```json
{
  "controls": [
    {
      "id":             "550e8400-e29b-41d4-a716-446655440000",
      "framework":      "SOC2",
      "cloud_provider": "Azure",
      "control_id":     "CC6.1",
      "domain":         "Encryption",
      "description":    "Key Vault keys must have rotation enabled.",
      "service_type":   "Key Vault",
      "extra_context":  "",
      "tags":           [],
      "created_by":     "usr-002",
      "created_at":     "2025-05-29T10:00:00+00:00"
    }
  ],
  "count": 1
}
```

---

#### `GET /api/controls/<id>`
**200 Response** — `{ "control": { ...same shape... } }`
**404** — `{ "error": "Control not found" }`

---

#### `POST /api/controls`
**Required fields:** `framework`, `cloud_provider`, `control_id`, `domain`, `description`
`cloud_provider` must be: `Azure` | `AWS` | `GCP`

**Request**
```json
{
  "framework":      "SOC2",
  "cloud_provider": "Azure",
  "control_id":     "CC6.1",
  "domain":         "Encryption",
  "description":    "Key Vault keys must have rotation policy enabled.",
  "service_type":   "Key Vault",
  "extra_context":  "Focus on production vaults only.",
  "tags":           ["prod","kv"]
}
```

**201 Response** — `{ "control": { ...full control object... } }`

---

#### `PUT /api/controls/<id>`
Partial update — send only fields you want to change.

**Request** _(example: update description only)_
```json
{ "description": "Updated description for CC6.1" }
```
**200 Response** — `{ "control": { ...updated object... } }`

---

#### `DELETE /api/controls/<id>`
**200** — `{ "deleted": "CC6.1", "id": "550e8400-..." }`
**404** — `{ "error": "Control not found" }`

---

### AUDIT PIPELINE  _(auditor + admin)_

#### `POST /api/audit/run`
Runs the full pipeline asynchronously:
`prompt → Groq script → execute → screenshot → Excel/PDF`

**Request**
```json
{
  "framework":        "SOC2",
  "cloud_provider":   "Azure",
  "control_id":       "CC6.1",
  "domain":           "Encryption",
  "description":      "Key Vault keys must have rotation policy enabled.",
  "service_type":     "Key Vault",
  "extra_context":    "Focus on production vaults.",
  "take_screenshots": true
}
```

**202 Response**
```json
{
  "job_id":   "a3f7b2c1",
  "status":   "started",
  "poll_url": "/api/jobs/a3f7b2c1"
}
```

**Angular pattern:** After receiving `job_id`, poll `GET /api/jobs/<job_id>` every 2–3 seconds until `status` is `"done"` or `"failed"`.

---

#### `POST /api/audit/generate`
Synchronous. Generates script via Groq but does NOT run it. (~5–15 s)

**Request** — same body as `/audit/run`

**200 Response**
```json
{
  "script":         "import sys\nimport os\n...",
  "model":          "llama-3.3-70b-versatile",
  "prompt_length":  1842
}
```

---

#### `POST /api/audit/execute`
Execute a previously generated script by filename.

**Request**
```json
{ "script_filename": "audit_CC6.1_20250529_120000.py" }
```

**202 Response**
```json
{ "job_id": "b4e8c9d2", "poll_url": "/api/jobs/b4e8c9d2" }
```

---

#### `POST /api/audit/batch`
Queue multiple saved controls in parallel.

**Request**
```json
{
  "control_ids": [
    "550e8400-e29b-41d4-a716-446655440000",
    "661f9511-f30c-52e5-b827-557766551111"
  ]
}
```

**202 Response**
```json
{
  "jobs": [
    { "control_uuid": "550e8400-...", "job_id": "c1d2e3f4", "poll_url": "/api/jobs/c1d2e3f4" },
    { "control_uuid": "661f9511-...", "job_id": "d4e5f6a7", "poll_url": "/api/jobs/d4e5f6a7" }
  ]
}
```

---

### JOBS  _(any authenticated user)_

#### `GET /api/jobs`
**Query params**
| Param | Values | Effect |
|-------|--------|--------|
| `status` | `running`, `done`, `failed` | Filter jobs by status |

**200 Response**
```json
{
  "jobs": [
    {
      "job_id":     "a3f7b2c1",
      "status":     "done",
      "stage":      "done",
      "created_at": "2025-05-29T10:00:00+00:00",
      "updated_at": "2025-05-29T10:03:22+00:00",
      "result": {
        "script_path":       "C:\\Users\\...\\Downloads\\audit_CC6.1_...py",
        "evidence_records":  12,
        "screenshot_count":  4,
        "excel_path":        "C:\\AuditBot\\output\\Evidence_CC6.1_....xlsx",
        "pdf_path":          "C:\\AuditBot\\output\\Evidence_CC6.1_....pdf"
      },
      "error": null,
      "history": [
        { "stage": "queued",          "at": "2025-05-29T10:00:00+00:00" },
        { "stage": "building_prompt", "at": "2025-05-29T10:00:01+00:00" },
        { "stage": "calling_groq",    "at": "2025-05-29T10:00:02+00:00" },
        { "stage": "script_generated","at": "2025-05-29T10:00:14+00:00", "meta": {"model":"llama-3.3-70b-versatile"} },
        { "stage": "running_script",  "at": "2025-05-29T10:00:15+00:00" },
        { "stage": "generating_report","at": "2025-05-29T10:03:10+00:00" },
        { "stage": "done",            "at": "2025-05-29T10:03:22+00:00" }
      ]
    }
  ],
  "count": 1
}
```

---

#### `GET /api/jobs/<job_id>`
Returns a single job — same shape as an item in `/api/jobs`.

**Pipeline stages (in order)**
```
queued → building_prompt → calling_groq → script_generated →
running_script → script_complete → capturing_screenshots →
generating_report → done
                              └→ failed  (terminal, check error field)
```

**404** — `{ "error": "Job 'xyz' not found" }`

---

#### `DELETE /api/jobs/<job_id>`
Remove a completed/failed job from memory.
**200** — `{ "cleared": "a3f7b2c1" }`

---

### REPORTS  _(any authenticated user; DELETE requires auditor+)_

#### `GET /api/reports`
**Query params**
| Param | Values | Effect |
|-------|--------|--------|
| `type` | `xlsx`, `pdf` | Filter by file type |

**200 Response**
```json
{
  "reports": [
    {
      "filename":    "Evidence_CC6.1_20250529_100322.xlsx",
      "size_bytes":  94208,
      "size_kb":     92.0,
      "modified_at": "2025-05-29T10:03:22",
      "type":        "XLSX"
    }
  ],
  "count": 1,
  "folder": "C:\\AuditBot\\output"
}
```

---

#### `GET /api/reports/summary`
**200 Response**
```json
{
  "excel_count":       3,
  "pdf_count":         3,
  "screenshot_count":  12,
  "latest_excel":      "Evidence_CC6.1_20250529_100322.xlsx",
  "latest_pdf":        "Evidence_CC6.1_20250529_100322.pdf",
  "output_folder":     "C:\\AuditBot\\output"
}
```

---

#### `GET /api/reports/download/<filename>`
Streams the file as a download.
Example: `GET /api/reports/download/Evidence_CC6.1_20250529_100322.xlsx`

In Angular use `HttpClient` with `responseType: 'blob'` and trigger a download.

---

#### `DELETE /api/reports/<filename>`
Role: `admin | auditor`
**200** — `{ "deleted": "Evidence_CC6.1_20250529_100322.xlsx" }`

---

#### `GET /api/reports/screenshots`
**200 Response**
```json
{
  "screenshots": [
    { "filename": "kv_keys_20250529_100100.png", "size_kb": 210.5, ... }
  ],
  "count": 4
}
```

---

### META  _(any authenticated user — use to populate Angular dropdowns)_

#### `GET /api/meta/frameworks`
```json
{ "frameworks": ["SOC2","ISO27001","NIST CSF","PCI-DSS","CIS","HIPAA","FedRAMP"] }
```

#### `GET /api/meta/clouds`
```json
{ "clouds": ["Azure","AWS","GCP"] }
```

#### `GET /api/meta/domains`
```json
{
  "domains": [
    "Access Control","Encryption","Logging & Monitoring",
    "Network Security","Data Protection","Identity",
    "Vulnerability Mgmt","Incident Response"
  ]
}
```

#### `GET /api/meta/pipeline-stages`
```json
{
  "stages": [
    "queued","building_prompt","calling_groq","script_generated",
    "running_script","script_complete","capturing_screenshots",
    "generating_report","done"
  ],
  "terminal_states": ["done","failed"]
}
```

---

### HEALTH  _(public, no auth)_

#### `GET /api/health`
```json
{ "status": "ok", "service": "AuditBot" }
```

---

## Angular HTTP Interceptor Template

```typescript
// auth.interceptor.ts
import { Injectable } from '@angular/core';
import { HttpInterceptor, HttpRequest, HttpHandler, HttpErrorResponse } from '@angular/common/http';
import { catchError, switchMap } from 'rxjs/operators';
import { throwError, BehaviorSubject } from 'rxjs';

@Injectable()
export class AuthInterceptor implements HttpInterceptor {
  private readonly BASE = 'http://localhost:5050/api';

  intercept(req: HttpRequest<any>, next: HttpHandler) {
    const token = sessionStorage.getItem('access_token');   // or a memory store
    const authReq = token
      ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } })
      : req;

    return next.handle(authReq).pipe(
      catchError((err: HttpErrorResponse) => {
        if (err.status === 401 && err.error?.code === 'TOKEN_EXPIRED') {
          // Refresh and retry
          return this.refreshToken().pipe(
            switchMap(newToken => {
              sessionStorage.setItem('access_token', newToken);
              return next.handle(
                req.clone({ setHeaders: { Authorization: `Bearer ${newToken}` } })
              );
            })
          );
        }
        return throwError(() => err);
      })
    );
  }

  private refreshToken() {
    const rt = sessionStorage.getItem('refresh_token');
    return this.http.post<{ access_token: string }>(
      `${this.BASE}/auth/refresh`, {},
      { headers: { Authorization: `Bearer ${rt}` } }
    ).pipe(map(r => r.access_token));
  }
}
```

---

## Job Polling Pattern

```typescript
// audit.service.ts
import { interval, switchMap, takeWhile, tap } from 'rxjs';

runAudit(payload: AuditPayload) {
  return this.http.post<{ job_id: string }>('/api/audit/run', payload).pipe(
    switchMap(({ job_id }) =>
      interval(2500).pipe(
        switchMap(() => this.http.get<Job>(`/api/jobs/${job_id}`)),
        tap(job => this.progressSubject.next(job)),
        takeWhile(job => !['done','failed'].includes(job.status), true)
      )
    )
  );
}
```

---

## Default Credentials  _(change before production)_

| Username | Password | Role |
|----------|----------|------|
| `admin`  | `admin123` | admin |
| `auditor`| `audit123` | auditor |
| `viewer` | `viewer123` | viewer |
