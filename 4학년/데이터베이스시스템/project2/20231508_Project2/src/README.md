Project 2 - 자동차 회사 데이터베이스 애플리케이션
컴퓨터공학과 20231508 강유영


=====================================================================
채점 환경 요약 (먼저 읽어주세요)
=====================================================================

- 본 애플리케이션은 과제 요구대로 MySQL C API와 ODBC를 모두 구현합니다.
    MySQL C API : Q1, Q3, Q4, Q5
    ODBC        : Q2, Q6, Q7

- ODBC 설치/DSN 등록 여부와 관계없이 7개 질의가 전부 동작합니다.
  ODBC를 사용하지 않는 환경(또는 ODBC 연결 실패 시)에는 Q2, Q6, Q7이
  자동으로 MySQL C API로 실행(fallback)됩니다. Q2의 인젝션 방지(Prepared
  Statement)도 그대로 유지됩니다.

- 따라서 ODBC를 설치하지 않으셔도 됩니다. MySQL 8.0+ 와
  MySQL C API(libmysqlclient)만 있으면 빌드, 실행됩니다.
  -> macOS는 섹션 4, Windows는 섹션 5만 따라 하시면 됩니다.

- ODBC 커넥터로 직접 채점하고 싶으시면 섹션 6(선택)을 따르세요.

[빌드 매크로 USE_ODBC]
- Windows: ODBC 헤더/라이브러리(odbc32.lib)가 Windows SDK에 기본 포함되므로
  자동 활성화됩니다.
- macOS/Linux: 빌드 시 -DUSE_ODBC 를 줄 때만 활성화됩니다
  (미지정 시 순수 MySQL C API로 빌드).


=====================================================================
1. 구성 파일
=====================================================================

database.h                     접속 정보 상수, 플랫폼/ODBC 헤더 분기, 함수 선언
main.cpp                       연결 관리, 7개 질의 구현, 메뉴 루프, C API <-> ODBC 라우팅
../database/schema.sql         스키마(테이블, 인덱스, CHECK, 트리거) 생성
../database/sample_data.sql    샘플 데이터 INSERT


=====================================================================
2. 1단계 - 데이터베이스 생성 (Windows, macOS 공통)
=====================================================================

MySQL 8.0 이상이 실행 중인 상태에서, 아래 두 스크립트를 순서대로 실행합니다.

    mysql -u root -p < ../database/schema.sql
    mysql -u root -p < ../database/sample_data.sql

- schema.sql 은 mydb 스키마를 DROP 후 재생성하므로 반복 실행해도 안전합니다.
- sample_data.sql 은 트리거(trg_check_vehicle_in_stock) 때문에 반드시
  schema.sql 다음에 실행해야 하며, 내부적으로 Stocks 를 Sale 보다 먼저
  INSERT 하도록 순서를 맞춰 두었습니다.


=====================================================================
3. 2단계 - 접속 정보 수정 (필수)
=====================================================================

접속 정보는 모두 database.h 상단 상수에 모여 있습니다.
본인(조교님) MySQL root 비밀번호로 수정해 주세요.

    // MySQL C API
    #define DB_HOST   "localhost"
    #define DB_USER   "root"
    #define DB_PASS   ""            // 본인 MySQL root 비밀번호 입력 (필수)
    #define DB_NAME   "mydb"
    #define DB_PORT   3306

    // ODBC (섹션 6에서 ODBC를 사용할 때만 의미 있음)
    #define ODBC_DSN  "MySQL_mydb"
    #define ODBC_USER "root"
    #define ODBC_PASS ""            // ODBC를 쓸 경우에만 비밀번호 입력

ODBC를 사용하지 않을 경우 ODBC_* 값은 수정하지 않아도 됩니다.


=====================================================================
4. 3단계 (A) - macOS 빌드, 실행   [기본/권장: MySQL C API 전용, ODBC 불필요]
=====================================================================

사전 준비: MySQL 8.0+ 설치(클라이언트 라이브러리 libmysqlclient 포함).
별도 ODBC 설치는 필요 없습니다.

4-1. Homebrew 로 MySQL 을 설치한 경우 (권장)

    g++ -std=c++17 main.cpp -o db_app $(mysql_config --cflags) $(mysql_config --libs) -L$(brew --prefix)/lib

4-2. 공식 설치 패키지(.dmg)로 MySQL 을 설치한 경우

    g++ -std=c++17 main.cpp -o db_app -I/usr/local/mysql/include -L/usr/local/mysql/lib -lmysqlclient

4-3. 실행

    ./db_app

- 실행 시 "Library not loaded ... libmysqlclient" 오류가 나면, 라이브러리
  경로를 지정해 실행하세요.
    Homebrew: DYLD_LIBRARY_PATH="$(brew --prefix)/lib" ./db_app
    공식 설치: DYLD_LIBRARY_PATH="/usr/local/mysql/lib" ./db_app

이 빌드에서는 USE_ODBC 가 꺼져 있어 7개 질의 모두 MySQL C API 로 실행됩니다.
시작 시 다음 메시지가 출력됩니다:
    [Build] ODBC disabled (USE_ODBC off) -> all queries use MySQL C API.


=====================================================================
5. 3단계 (B) - Windows 빌드, 실행
=====================================================================

Windows SDK에 ODBC가 기본 포함되어 USE_ODBC 가 자동 활성화됩니다
(헤더 sql.h + odbc32.lib). DSN을 등록하지 않으면 Q2, Q6, Q7은 자동으로
MySQL C API로 실행되므로, ODBC DSN 설정 없이도 7개 질의가 모두 동작합니다.

5-1. 컴파일 (Visual Studio x64 Native Tools 명령 프롬프트)
     본인의 MySQL Server 설치 경로에 맞춰 /I 및 /LIBPATH 경로를 조정해 주세요.

    cl /EHsc /std:c++17 main.cpp
       /I "C:\Program Files\MySQL\MySQL Server 8.0\include"
       /link /LIBPATH:"C:\Program Files\MySQL\MySQL Server 8.0\lib"
       libmysql.lib odbc32.lib

5-2. 실행

    main.exe

- 실행 에러(libmysql.dll 관련) 발생 시: libmysql.dll 을 main.exe 와 같은
  폴더에 복사하거나, MySQL lib 경로를 시스템 PATH 에 추가하세요.


=====================================================================
6. (선택) macOS 에서 ODBC 커넥터까지 사용하려면
=====================================================================

이 섹션은 ODBC 경로를 직접 채점하고 싶을 때만 따르면 됩니다.
섹션 4만으로도 7개 질의는 모두 동작합니다.

6-1. 드라이버 매니저 + MySQL ODBC 드라이버 설치

    brew install unixodbc
    MySQL Connector/ODBC (macOS ARM, TAR) 다운로드 후 압축 해제:
    https://dev.mysql.com/downloads/connector/odbc/

6-2. DSN 등록 (~/Library/ODBC/)

~/Library/ODBC/odbcinst.ini
    [MySQL ODBC 9 Unicode Driver]
    Driver = <Connector_압축해제_절대경로>/lib/libmyodbc9w.so

~/Library/ODBC/odbc.ini
    [MySQL_mydb]
    Driver   = MySQL ODBC 9 Unicode Driver
    Server   = localhost
    Port     = 3306
    Database = mydb
    User     = root
    Password = <본인 비밀번호>
    Socket   = /tmp/mysql.sock

6-3. ODBC 활성화하여 빌드, 실행

    g++ -std=c++17 -DUSE_ODBC main.cpp -o db_app \
        $(mysql_config --cflags) $(mysql_config --libs) \
        -I$(brew --prefix)/include -L$(brew --prefix)/lib -lodbc
    ./db_app

- 정상 연결 시 시작 화면에 [ODBC] connected via DSN 'MySQL_mydb' 가 출력되고,
  Q2, Q6, Q7 메뉴가 [ODBC] 로 표시됩니다.
- DSN 설정이 잘못되어 ODBC 연결이 실패해도 프로그램은 종료되지 않고,
  Q2, Q6, Q7 은 MySQL C API 로 자동 폴백합니다.


=====================================================================
7. 메뉴별 기능 및 사용 API
=====================================================================

메뉴  질의 기능                             기본 커넥터    ODBC 미사용 시       Prepared Statement
1    지난 3개년 자동차 판매 트렌드 분석       MySQL C API   MySQL C API         -
2    결함 부품 추적 (공급사, 기간 입력)        ODBC          MySQL C API 폴백     O
3    지난 1년 매출 상위 2개 브랜드            MySQL C API   MySQL C API         -
4    지난 1년 판매량 상위 2개 브랜드          MySQL C API   MySQL C API         -
5    차종별 계절 판매 패턴 (차종 입력)        MySQL C API   MySQL C API         O
6    대리점별 평균 재고 보유 효율             ODBC          MySQL C API 폴백     -
7    공급업체별 모델 커버리지 순위            ODBC          MySQL C API 폴백     -

입력 예시
- Q2: [Supplier] ZF Friedrichshafen / [From] 2024-01-01 / [To] 2024-06-30
- Q5: [Body style] convertible  (sedan / SUV / truck / hatchback / coupe 도 가능)

메뉴 화면의 [MySQL C API*] 표시는 "원래 ODBC 질의이나 현재 ODBC 미연결이라
C API로 실행됨" 을 의미합니다.


=====================================================================
8. 동작 방식 (커넥터 라우팅) 요약
=====================================================================

1) 시작 시 MySQL C API 연결은 필수(실패하면 종료). ODBC 연결은 선택이며,
   실패해도 종료하지 않습니다.
2) Q2, Q6, Q7 은 실행 시점에 ODBC 연결 여부를 확인하여
     ODBC 가 연결돼 있으면 -> ODBC 로 실행
     아니면(미빌드/미연결)   -> 동일 SQL 을 MySQL C API 로 실행
3) 두 커넥터 모두 오류 처리(mysql_error / SQLGetDiagRec)와 핸들 해제를
   수행합니다.
4) 사용자 입력 질의(Q2, Q5)는 어느 경로에서든 Prepared Statement 매개변수
   바인딩으로 SQL 인젝션을 방지합니다.


=====================================================================
9. 문제 해결 (Troubleshooting)
=====================================================================

증상                                       해결
------------------------------------------  -----------------------------------------------
mysql.h: No such file or directory          $(mysql_config --cflags) 사용(섹션 4-1) 또는
                                            -I 에 MySQL include 경로 지정
링크 시 library 'zstd'/'ssl' not found      명령 끝에 -L$(brew --prefix)/lib 추가
실행 시 libmysqlclient 를 못 찾음            DYLD_LIBRARY_PATH 지정(섹션 4-3)
[MySQL] connection failed: Access denied    database.h 의 DB_PASS 를 올바른 비밀번호로 수정
[MySQL] Unknown database 'mydb'             섹션 2의 schema.sql / sample_data.sql 먼저 실행
[ODBC] SQLConnect failed                    정상 동작 - Q2, Q6, Q7 은 C API 로 자동 폴백
                                            ODBC 채점 시 섹션 6 확인