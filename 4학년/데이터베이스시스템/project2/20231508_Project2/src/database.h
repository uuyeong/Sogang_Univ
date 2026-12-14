// MySQL C API (Q1·Q3·Q4·Q5)와 ODBC (Q2·Q6·Q7)를 모두 사용
#ifndef DATABASE_H
#define DATABASE_H

// ODBC 사용 여부
// Windows : ODBC 헤더/라이브러리(odbc32.lib)가 Windows SDK에 기본 포함되므로 자동 활성화
// 그 외   : 빌드 시 -DUSE_ODBC 를 줄 때만 활성화 (unixODBC/iODBC 필요)
// USE_ODBC가 꺼져 있으면 7개 질의 전부 MySQL C API로 동작하므로,
// ODBC가 설치되지 않은 환경에서도 빌드·실행
#ifdef _WIN32
  #include <windows.h>
  #ifndef USE_ODBC
    #define USE_ODBC
  #endif
#endif

#ifdef USE_ODBC
  #include <sql.h>
  #include <sqlext.h>
#endif

#include <mysql.h>

// MySQL C API 접속 정보
#define DB_HOST   "localhost"
#define DB_USER   "root"
#define DB_PASS   ""            // MySQL root 비밀번호
#define DB_NAME   "mydb"
#define DB_PORT   3306
#define DB_SOCKET NULL

#ifdef USE_ODBC
#define ODBC_DSN  "MySQL_mydb"  // ODBC 데이터 원본 관리자에서 등록한 DSN 이름
#define ODBC_USER "root"
#define ODBC_PASS ""            // MySQL root 비밀번호 입력
#endif

extern MYSQL* g_mysql;
#ifdef USE_ODBC
extern SQLHENV g_env;
extern SQLHDBC g_dbc;
#endif

bool connectMySQL();
#ifdef USE_ODBC
bool connectODBC();
#endif
void disconnectAll();

// 7개 질의 함수
void executeSalesTrendsQuery();           // Q1 - MySQL C API
void executeDefectivePartTrackingQuery(); // Q2 - ODBC(prepared) / C API(prepared) 폴백
void executeTopBrandsByRevenueQuery();    // Q3 - MySQL C API
void executeTopBrandsByUnitSalesQuery();  // Q4 - MySQL C API
void executeSeasonalSalesQuery();         // Q5 - MySQL C API, prepared statement
void executeDealerInventoryQuery();       // Q6 - ODBC / C API 폴백
void executeSupplierCoverageQuery();      // Q7 - ODBC / C API 폴백

#endif
