# 사고의 실험실 ERP

학원에서 학생과 클래스, 출결, 수업 일지, 성적, 원비를 함께 관리하는 웹 프로그램입니다. Flask와 SQLite로 동작하며 출석부와 월간 보고서를 PDF로 출력합니다.

## 처음 실행하기

Python 3.12가 설치된 Windows에서 저장소 폴더를 열고 PowerShell로 실행합니다. 운영 환경의 `ERP_*` 변수가 설정되지 않은 독립 환경을 사용하세요.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src/manage_users.py admin
.\.venv\Scripts\python.exe src/app.py
```

관리자 비밀번호는 터미널의 입력 안내가 나타나면 10자 이상으로 정합니다. [로컬 ERP](http://127.0.0.1:8768)에 접속해 방금 설정한 계정으로 로그인합니다. 서버를 종료하려면 터미널에서 Ctrl+C를 누르세요.

- 처음 실행하면 `src/schema.sql`을 바탕으로 `data/academy.sqlite3`에 빈 데이터베이스를 만듭니다.
- 관리자 계정은 하나입니다. 같은 아이디로 `manage_users.py`를 다시 실행하면 비밀번호가 바뀌고 기존 세션이 종료됩니다.
- 클래스와 학생을 등록하고 수강생을 연결하면 출결과 수업 내용을 기록할 수 있습니다.
- 성적 관리에서 시험과 과목을 등록하고 응시 학생, 점수, 문항별 응답을 입력합니다. 배포본의 문항 목록은 비어 있습니다.

## 소스 구성

| 경로 | 역할 |
| --- | --- |
| `src/app.py`, `src/auth.py` | 앱 실행, 데이터베이스 초기화, 인증 |
| `src/templates/`, `src/static/` | 화면, 스타일, 브라우저 동작 |
| `src/grades.py`, `src/item_analysis.py` | 시험 관리, 점수와 문항 분석 |
| `src/tuition.py` | 수강료와 납부 내역 |
| `src/reports.py`, `src/monthly_report.py` | PDF 출력 |
| `tests/` | 가상 자료를 사용하는 자동 검사 |

## 개발용 검사

Python 검사에는 개발용 패키지가 필요합니다. 화면 로직은 Node.js 24에서 검사했습니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
New-Item -ItemType Directory -Force cache | Out-Null
.\.venv\Scripts\python.exe -m unittest discover -s tests
$tests = Get-ChildItem tests -Filter 'test*.cjs' | Select-Object -ExpandProperty FullName
node --test $tests
```

## 자료 관리

이 저장소에는 실행에 필요한 코드와 글꼴, 로고, 테스트만 담습니다. 학생 정보와 운영 계정, 실제 시험 자료, 원본 데이터베이스 및 백업을 커밋하지 마세요. 테스트에는 임시 데이터베이스와 가상 문항을 사용합니다. 개발 환경에서 운영 데이터베이스를 연결하지 마세요.

Paperlogy 글꼴의 사용 조건은 [SIL Open Font License](src/static/fonts/OFL-Paperlogy.txt)에서 확인할 수 있습니다.
