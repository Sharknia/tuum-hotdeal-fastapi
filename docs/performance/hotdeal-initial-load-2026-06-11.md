# `/hotdeal` 초기 로딩 개선 측정

측정일: 2026-06-11

## 범위

- 기존 초기 API 흐름: `/api/user/v1/me`, `/api/hotdeal/v1/sites`, `/api/hotdeal/v1/keywords`
- 변경 초기 API 흐름: `/api/hotdeal/v1/bootstrap`
- 기존 로고: Supabase Storage PNG
- 변경 로고: `static/assets/tuum-logo.c2279347.lossless.webp`

## 방법

- API는 동일 ASGI 앱에서 `httpx.ASGITransport`로 40회 반복 측정했다.
- DB와 네트워크 변동을 제외하고 요청 분리 비용과 응답 직렬화 차이를 보기 위해 사용자/키워드 조회 함수는 동일한 고정 데이터를 반환하도록 패치했다.
- 기존 프론트 흐름과 동일하게 `/me`와 `/sites`를 먼저 시작하고, `/sites` 완료 뒤 `/keywords`를 요청했다.
- 로고 원본은 실제 Supabase URL에서 5회 다운로드해 측정했고, 변경 로고는 로컬 StaticFiles 경로에서 20회 측정했다.
- 절대 시간은 로컬 계측값이므로 운영 CDN/네트워크와 다를 수 있다. 요청 수와 전송 바이트 차이는 변경 효과 판단의 주 근거다.

## 결과

| 항목 | 변경 전 | 변경 후 | 개선 |
| --- | ---: | ---: | ---: |
| 초기 데이터 요청 수 | 3 | 1 | 66.7% 감소 |
| 초기 데이터 응답 바이트 | 904 B | 934 B | 30 B 증가 |
| 초기 데이터 median | 3.516 ms | 1.217 ms | 65.4% 감소 |
| 초기 데이터 p95 | 3.910 ms | 1.572 ms | 59.8% 감소 |
| 로고 요청 수 | 1 외부 요청 | 1 앱 정적 요청 | 외부 도메인 제거 |
| 로고 바이트 | 1,313,943 B | 728,206 B | 44.6% 감소 |
| 로고 median | 27.866 ms | 3.417 ms | 87.7% 감소 |

## 품질 검증

- 원본 PNG 크기: 1,313,943 B
- lossless WebP 크기: 728,206 B
- 이미지 크기: 1024x1024
- 변환 방식: `Pillow` WebP `lossless=True`, `quality=100`, `method=6`
- 픽셀 검증: 원본 PNG와 변환 WebP를 RGBA로 디코딩한 뒤 `ImageChops.difference` 결과가 비어 있음을 확인했다.

## 측정 출력

```text
baseline_api: requests=3 bytes=904 median_ms=3.516 p95_ms=3.910 min_ms=3.302 max_ms=4.681
after_bootstrap_api: requests=1 bytes=934 median_ms=1.217 p95_ms=1.572 min_ms=1.194 max_ms=50.601
baseline_logo_external: requests=1 bytes=1313943 median_ms=27.866 min_ms=26.984 max_ms=641.472
after_logo_local: requests=1 bytes=728206 median_ms=3.417 min_ms=2.925 max_ms=8.820
logo_byte_reduction=44.6%
```
