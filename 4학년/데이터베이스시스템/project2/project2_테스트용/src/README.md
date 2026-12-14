Project 2 - 자동차 회사 데이터베이스 애플리케이션
컴퓨터공학과 20231508 강유영


[개발 환경 안내]
본 프로젝트는 macOS (Apple Silicon) 환경에서 작성, 테스트했습니다.
환경에 맞게 Windows(섹션 5) 또는 macOS(섹션 6) 중 하나를 따라
빌드하고 실행하시면 됩니다. 두 경우 모두 동일하게 동작하도록
database.h에서 #ifdef _WIN32로 플랫폼 헤더를 분기했습니다.


=====================================================================
1. 구성 파일
=====================================================================

database.h                     연결 정보 상수, 플랫폼 헤더, 함수 선언
main.cpp                       연결 관리, 7개 질의 구현, 메뉴 루프
../database/schema.sql         스키마(테이블, 인덱스, CHECK, 트리거) 생성
../database/sample_data.sql    샘플 데이터 INSERT



=====================================================================
2. 공통 1단계 - 데이터베이스 생성 (Windows, macOS 동일)
=====================================================================

MySQL 8.0 이상이 실행 중인 상태에서, 아래 두 스크립트를 순서대로 실행합니다.

    mysql -u root -p < ../database/schema.sql
    mysql -u root -p < ../database/sample_data.sql

- schema.sql은 mydb 스키마를 DROP 후 재생성하므로 반복 실행해도 안전합니다.
- sample_data.sql은 트리거(trg_check_vehicle_in_stock) 때문에 반드시
  schema.sql 다음에 실행해야 하며, 내부적으로 Stocks를 Sale보다 먼저
  INSERT하도록 순서를 맞춰 두었습니다.



=====================================================================
3. 공통 2단계 - DB 연결 정보 수정 (필수)
=====================================================================

연결 정보는 모두 database.h 상단 상수에 모여 있습니다.
조교님의 MySQL 비밀번호로 아래 두 곳을 반드시 수정해 주세요.

    // MySQL C API
    #define DB_HOST   "localhost"
    #define DB_USER   "root"
    #define DB_PASS   ""            // 본인 MySQL root 비밀번호 입력
    #define DB_NAME   "mydb"
    #define DB_PORT   3306

    // ODBC
    #define ODBC_DSN  "MySQL_mydb"  // 아래에서 만들 DSN 이름과 동일해야 함
    #define ODBC_USER "root"
    #define ODBC_PASS ""            // 본인 MySQL root 비밀번호 입력



=====================================================================
4. Windows에서 빌드, 실행
=====================================================================

4-1. ODBC DSN 등록
- 제공된 실습 안내서를 참고하여 아래 핵심 설정값으로 시스템 DSN을 등록합니다.
  * Data Source Name : MySQL_mydb (database.h의 ODBC_DSN 설정과 일치 필수)
  * TCP/IP Server    : localhost (Port: 3306)
  * User / Database  : root / mydb

4-2. 컴파일 및 실행
- Visual Studio x64 Native Tools 명령 프롬프트에서 아래 명령어로 빌드합니다.
  (※ 본인의 MySQL Server 설치 경로에 맞춰 /I 및 /link /LIBPATH 경로를 조정해 주세요.)

    cl /EHsc /std:c++17 main.cpp /I "C:\Program Files\MySQL\MySQL Server 8.0\include" /link /LIBPATH:"C:\Program Files\MySQL\MySQL Server 8.0\lib" libmysql.lib odbc32.lib

- 빌드 후 아래 명령어로 실행합니다.
  (※ 실행 에러 발생 시 libmysql.dll 파일을 실행 파일과 같은 폴더에 복사하거나 MySQL lib 경로를 시스템 PATH에 추가하세요.)

    main.exe



=====================================================================
5. macOS에서 빌드, 실행 (작성자 환경)
=====================================================================

5-1. 필수 패키지 및 드라이버 설치
- iODBC 매니저 설치 및 MySQL Connector/ODBC(macOS ARM, TAR 버전)를 다운로드하여 압축을 해제합니다.
  (다운로드: https://dev.mysql.com/downloads/connector/odbc/)

    brew install mysql libiodbc
    brew services start mysql

5-2. iODBC 드라이버 및 DSN 등록
- iODBC 설정 폴더(~/Library/ODBC/) 내 파일들을 아래와 같이 작성합니다.

  [~/Library/ODBC/odbcinst.ini]
  Driver = <Connector_압축해제_절대경로>/lib/libmyodbc9w.so 기입

  [~/Library/ODBC/odbc.ini]
  [MySQL_mydb]  (※ database.h의 ODBC_DSN 설정과 일치 필수)
  Driver   = MySQL ODBC 9 Unicode Driver
  Server   = localhost
  Database = mydb
  Port     = 3306
  User     = root
  Password = <본인_비밀번호>
  Socket   = /tmp/mysql.sock

5-3. 컴파일 및 실행
- 아래 명령어로 iODBC 및 MySQL Client 라이브러리를 링크하여 컴파일합니다.

    g++ -std=c++17 -I/opt/homebrew/opt/libiodbc/include -I/opt/homebrew/opt/mysql-client/include/mysql main.cpp -o db_app -L/opt/homebrew/opt/libiodbc/lib -L/opt/homebrew/opt/mysql-client/lib -lmysqlclient -liodbc

- 런타임 공유 라이브러리 경로(DYLD_LIBRARY_PATH)를 지정하여 애플리케이션을 실행합니다.

    DYLD_LIBRARY_PATH="<Connector_압축해제_경로>/lib:/opt/homebrew/opt/libiodbc/lib" ./db_app



=====================================================================
6. 메뉴별 기능 및 구현 API 명세
=====================================================================

본 애플리케이션은 과제 요구사항에 따라 7개의 핵심 질의 기능별로 MySQL C API와 ODBC를 분리하여 처리하도록 설계되었습니다. 사용자 입력을 받는 질의(Q2, Q5)는 SQL 인젝션 방지를 위해 Prepared Statement(? 매개변수 바인딩)를 필수 적용했습니다.

메뉴 | 질의 기능 명칭 | 사용 API 커넥터 | Prepared Statement 여부
---|---|---|---
1 | 지난 3개년 자동차 판매 트렌드 분석 | MySQL C API | X (정적 질의)
2 | 결함 부품 추적 (공급사, 기간 입력) | ODBC | O (SQLPrepare / Bind)
3 | 지난 1년 매출 상위 2개 브랜드 조회 | MySQL C API | X (정적 질의)
4 | 지난 1년 판매량 상위 2개 브랜드 조회 | MySQL C API | X (정적 질의)
5 | 차종별 계절 판매 패턴 분석 (차종 입력)| MySQL C API | O (mysql_stmt_prepare)
6 | 대리점별 평균 재고 보유 효율 평가 | ODBC | X (정적 질의)
7 | 공급업체별 모델 커버리지 순위 산출 | ODBC | X (정적 질의)

- 입력 형식 예시 (Q2): [Supplier] ZF Friedrichshafen / [Date] 2024-01-01 ~ 2024-06-30
- 입력 형식 예시 (Q5): [Body Style] convertible (sedan/SUV/truck/hatchback/coupe 등 가능)

- 에러 및 자원 관리: MySQL(mysql_error) 및 ODBC(SQLGetDiagRec) 전용 진단 함수를 통해 예외 처리를 완벽히 수행하며, 프로그램 종료(0번) 시 모든 문장(Statement) 핸들과 세션 연결을 안전하게 해제(Disconnect)합니다.