// MySQL C API (Q1·Q3·Q4·Q5)와 ODBC (Q2·Q6·Q7)를 모두 사용 
#ifndef DATABASE_H
#define DATABASE_H

#ifdef _WIN32
  #include <windows.h>
#endif

#include <sql.h>
#include <sqlext.h>
#include <mysql.h>

// MySQL C API 접속 정보
#define DB_HOST   "localhost"
#define DB_USER   "root"
#define DB_PASS   "YOUR_PASSWORD"  // ← 본인 MySQL root 비밀번호 입력
#define DB_NAME   "mydb"
#define DB_PORT   3306
#define DB_SOCKET NULL

#define ODBC_DSN  "MySQL_mydb"  // ODBC 데이터 원본 관리자에서 등록한 DSN 이름
#define ODBC_USER "root"
#define ODBC_PASS "YOUR_PASSWORD"  // ← 본인 MySQL root 비밀번호 입력

extern MYSQL*   g_mysql;
extern SQLHENV  g_env;    
extern SQLHDBC  g_dbc;    

bool connectMySQL();
bool connectODBC();
void disconnectAll();

// 7개 질의 함수
void executeSalesTrendsQuery();           // Q1 - MySQL C API
void executeDefectivePartTrackingQuery(); // Q2 - ODBC, prepared statement
void executeTopBrandsByRevenueQuery();    // Q3 - MySQL C API 
void executeTopBrandsByUnitSalesQuery();  // Q4 - MySQL C API 
void executeSeasonalSalesQuery();         // Q5 - MySQL C API, prepared statement
void executeDealerInventoryQuery();       // Q6 - ODBC
void executeSupplierCoverageQuery();      // Q7 - ODBC

#endif
