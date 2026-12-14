/*

MySQL C API : Q1(판매 트렌드), Q3(매출 Top2), Q4(판매량 Top2), Q5(계절 패턴 - prepared statement)
ODBC        : Q2(결함 부품 추적 - prepared statement), Q6(딜러 재고 효율), Q7(공급업체 커버리지)

매개변수화 질의(Q2: ODBC, Q5: MySQL C API)로 SQL 인젝션을 방지하고, 
두 API 모두 오류 처리(mysql_error / SQLGetDiagRec)와 핸들 해제를 수행

*/

#include "database.h"

#include <iostream>
#include <iomanip>
#include <string>
#include <vector>
#include <cstring>

using std::cout;
using std::cerr;
using std::endl;
using std::string;

// database.h에서 extern으로 선언한 전역 연결 핸들의 실제 정의
MYSQL*  g_mysql = nullptr;
SQLHENV g_env   = SQL_NULL_HENV;
SQLHDBC g_dbc   = SQL_NULL_HDBC;

 // 1. 입력 헬퍼 =====================================================================
static string readLine(const string& prompt) {
    cout << prompt;
    string line;
    std::getline(std::cin, line);
    return line;
}

// 앞뒤 공백 제거
static string trim(const string& s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

// YYYY-MM-DD 형식인지 간단 검증
static bool isValidDate(const string& d) {
    if (d.size() != 10 || d[4] != '-' || d[7] != '-') return false;
    for (size_t i = 0; i < d.size(); ++i) {
        if (i == 4 || i == 7) continue;
        if (!isdigit(static_cast<unsigned char>(d[i]))) return false;
    }
    return true;
}

// 메뉴 (숫자가 아니면 -1 반환)
static int getUserChoice() {
    string line = trim(readLine("\nSelect a query (0-7): "));
    if (line.empty()) return -1;
    for (char c : line)
        if (!isdigit(static_cast<unsigned char>(c))) return -1;
    try {
        return std::stoi(line);
    } catch (...) {
        return -1;
    }
}

// 2.MySQL C API 헬퍼 =====================================================================
static void mysqlReportError(const char* context) {
    cerr << "[MySQL] " << context << ": " << mysql_error(g_mysql) << endl;
}

// 매개변수 없는 질의를 실행, 결과를 표 형태로 출력 (Q1, Q3, Q4)
static bool runMySQLQueryAndPrint(const char* sql) {
    if (mysql_query(g_mysql, sql) != 0) {
        mysqlReportError("query failed");
        return false;
    }
    MYSQL_RES* res = mysql_store_result(g_mysql);
    if (res == nullptr) {
        // 결과 집합이 없는 경우 -> 오류인지, 원래 결과가 없는 문장인지 구분
        if (mysql_field_count(g_mysql) != 0) {
            mysqlReportError("store_result failed");
            return false;
        }
        cout << "(no result set)" << endl;
        return true;
    }

    unsigned int nfields = mysql_num_fields(res);
    MYSQL_FIELD* fields  = mysql_fetch_fields(res);

    // 헤더와 데이터를 보고 각 열의 출력 폭을 계산 
    std::vector<size_t> width(nfields);
    std::vector<std::vector<string>> rows;
    for (unsigned int i = 0; i < nfields; ++i)
        width[i] = strlen(fields[i].name);

    MYSQL_ROW row;
    while ((row = mysql_fetch_row(res)) != nullptr) {
        unsigned long* lengths = mysql_fetch_lengths(res);
        std::vector<string> cells(nfields);
        for (unsigned int i = 0; i < nfields; ++i) {
            cells[i] = row[i] ? string(row[i], lengths[i]) : string("NULL");
            if (cells[i].size() > width[i]) width[i] = cells[i].size();
        }
        rows.push_back(std::move(cells));
    }

    cout << "  ";
    for (unsigned int i = 0; i < nfields; ++i)
        cout << std::left << std::setw(static_cast<int>(width[i]) + 2) << fields[i].name;
    cout << "\n  ";
    for (unsigned int i = 0; i < nfields; ++i)
        cout << string(width[i], '-') << "  ";
    cout << endl;

    for (const auto& cells : rows) {
        cout << "  ";
        for (unsigned int i = 0; i < nfields; ++i)
            cout << std::left << std::setw(static_cast<int>(width[i]) + 2) << cells[i];
        cout << endl;
    }
    cout << "(" << rows.size() << " row(s))" << endl;

    mysql_free_result(res);
    return true;
}

// 3. ODBC 헬퍼 =====================================================================
static void odbcReportError(SQLSMALLINT handleType, SQLHANDLE handle, const char* context) {
    SQLCHAR     sqlState[6];
    SQLCHAR     message[SQL_MAX_MESSAGE_LENGTH];
    SQLINTEGER  nativeError;
    SQLSMALLINT textLen;
    SQLSMALLINT rec = 1;
    cerr << "[ODBC] " << context << ":" << endl;
    while (SQLGetDiagRec(handleType, handle, rec, sqlState, &nativeError,
                         message, sizeof(message), &textLen) == SQL_SUCCESS) {
        cerr << "   SQLSTATE " << sqlState << " (" << nativeError << "): "
             << message << endl;
        ++rec;
    }
}

// ODBC 결과 집합을 표로 출력
static bool printODBCResult(SQLHSTMT stmt) {
    SQLSMALLINT ncols = 0;
    if (!SQL_SUCCEEDED(SQLNumResultCols(stmt, &ncols))) {
        odbcReportError(SQL_HANDLE_STMT, stmt, "SQLNumResultCols failed");
        return false;
    }

    std::vector<string> headers(ncols);
    std::vector<size_t> width(ncols);
    for (SQLSMALLINT i = 0; i < ncols; ++i) {
        SQLCHAR     name[128];
        SQLSMALLINT nameLen = 0, dataType = 0, decimals = 0, nullable = 0;
        SQLULEN     colSize = 0;
        SQLDescribeCol(stmt, static_cast<SQLUSMALLINT>(i + 1), name, sizeof(name),
                       &nameLen, &dataType, &colSize, &decimals, &nullable);
        headers[i] = reinterpret_cast<char*>(name);
        width[i]   = headers[i].size();
    }

    // 열 폭을 맞추기 위해 행을 먼저 버퍼링
    std::vector<std::vector<string>> rows;
    SQLRETURN rc;
    while ((rc = SQLFetch(stmt)) == SQL_SUCCESS || rc == SQL_SUCCESS_WITH_INFO) {
        std::vector<string> cells(ncols);
        for (SQLSMALLINT i = 0; i < ncols; ++i) {
            char       buf[512];
            SQLLEN     ind = 0;
            SQLRETURN  g = SQLGetData(stmt, static_cast<SQLUSMALLINT>(i + 1),
                                      SQL_C_CHAR, buf, sizeof(buf), &ind);
            if (SQL_SUCCEEDED(g))
                cells[i] = (ind == SQL_NULL_DATA) ? string("NULL") : string(buf);
            else
                cells[i] = "?";
            if (cells[i].size() > width[i]) width[i] = cells[i].size();
        }
        rows.push_back(std::move(cells));
    }

    cout << "  ";
    for (SQLSMALLINT i = 0; i < ncols; ++i)
        cout << std::left << std::setw(static_cast<int>(width[i]) + 2) << headers[i];
    cout << "\n  ";
    for (SQLSMALLINT i = 0; i < ncols; ++i)
        cout << string(width[i], '-') << "  ";
    cout << endl;

    for (const auto& cells : rows) {
        cout << "  ";
        for (SQLSMALLINT i = 0; i < ncols; ++i)
            cout << std::left << std::setw(static_cast<int>(width[i]) + 2) << cells[i];
        cout << endl;
    }
    cout << "(" << rows.size() << " row(s))" << endl;
    return true;
}

// 매개변수 없는 ODBC 질의를 실행하고 출력 (Q6, Q7)
static bool runODBCQueryAndPrint(const char* sql) {
    SQLHSTMT stmt = SQL_NULL_HSTMT;
    if (!SQL_SUCCEEDED(SQLAllocHandle(SQL_HANDLE_STMT, g_dbc, &stmt))) {
        odbcReportError(SQL_HANDLE_DBC, g_dbc, "alloc statement failed");
        return false;
    }
    bool ok = false;
    if (SQL_SUCCEEDED(SQLExecDirect(stmt, (SQLCHAR*)sql, SQL_NTS)))
        ok = printODBCResult(stmt);
    else
        odbcReportError(SQL_HANDLE_STMT, stmt, "SQLExecDirect failed");

    SQLFreeHandle(SQL_HANDLE_STMT, stmt);
    return ok;
}

// 4. 연결 생성/종료 =====================================================================
// MySQL C API 연결
bool connectMySQL() {
    g_mysql = mysql_init(nullptr);
    if (g_mysql == nullptr) {
        cerr << "[MySQL] mysql_init failed (out of memory)" << endl;
        return false;
    }
    if (mysql_real_connect(g_mysql, DB_HOST, DB_USER, DB_PASS, DB_NAME,
                           DB_PORT, DB_SOCKET, 0) == nullptr) {
        mysqlReportError("connection failed");
        mysql_close(g_mysql);
        g_mysql = nullptr;
        return false;
    }
    cout << "[MySQL C API] connected to '" << DB_NAME << "' on "
         << DB_HOST << ":" << DB_PORT << endl;
    return true;
}

// ODBC 연결
bool connectODBC() {
    if (!SQL_SUCCEEDED(SQLAllocHandle(SQL_HANDLE_ENV, SQL_NULL_HANDLE, &g_env))) {
        cerr << "[ODBC] could not allocate environment handle" << endl;
        return false;
    }
    SQLSetEnvAttr(g_env, SQL_ATTR_ODBC_VERSION, (SQLPOINTER)SQL_OV_ODBC3, 0);

    if (!SQL_SUCCEEDED(SQLAllocHandle(SQL_HANDLE_DBC, g_env, &g_dbc))) {
        odbcReportError(SQL_HANDLE_ENV, g_env, "could not allocate connection handle");
        SQLFreeHandle(SQL_HANDLE_ENV, g_env);
        g_env = SQL_NULL_HENV;
        return false;
    }

    SQLRETURN rc = SQLConnect(g_dbc,
                              (SQLCHAR*)ODBC_DSN,  SQL_NTS,
                              (SQLCHAR*)ODBC_USER, SQL_NTS,
                              (SQLCHAR*)ODBC_PASS, SQL_NTS);
    if (!SQL_SUCCEEDED(rc)) {
        odbcReportError(SQL_HANDLE_DBC, g_dbc, "SQLConnect failed (check DSN '" ODBC_DSN "')");
        SQLFreeHandle(SQL_HANDLE_DBC, g_dbc);
        SQLFreeHandle(SQL_HANDLE_ENV, g_env);
        g_dbc = SQL_NULL_HDBC;
        g_env = SQL_NULL_HENV;
        return false;
    }
    cout << "[ODBC]        connected via DSN '" << ODBC_DSN << "'" << endl;
    return true;
}

// 두 연결을 닫고 모든 핸들을 해제
void disconnectAll() {
    if (g_mysql) {
        mysql_close(g_mysql);
        g_mysql = nullptr;
    }
    if (g_dbc != SQL_NULL_HDBC) {
        SQLDisconnect(g_dbc);
        SQLFreeHandle(SQL_HANDLE_DBC, g_dbc);
        g_dbc = SQL_NULL_HDBC;
    }
    if (g_env != SQL_NULL_HENV) {
        SQLFreeHandle(SQL_HANDLE_ENV, g_env);
        g_env = SQL_NULL_HENV;
    }
}

//5. 7개 질의 =====================================================================

// Q1 - 지난 3년 판매 트렌드: 브랜드 / 연·월·주 / 구매자 성별 / 소득 구간별 집계
void executeSalesTrendsQuery() {
    cout << "\n=== Q1: Sales Trends (past 3 years) ===" << endl;
    const char* sql =
        "SELECT b.brand_name AS brand, "
        "       YEAR(s.sale_date)  AS yr, "
        "       MONTH(s.sale_date) AS mon, "
        "       WEEK(s.sale_date, 3) AS wk, "
        "       c.gender, "
        "       CASE WHEN c.annual_income <  40000 THEN '0-40k' "
        "            WHEN c.annual_income <  80000 THEN '40-80k' "
        "            WHEN c.annual_income < 120000 THEN '80-120k' "
        "            ELSE '120k+' END AS income_range, "
        "       COUNT(*)            AS units, "
        "       SUM(s.sale_price)   AS revenue "
        "FROM Sale s "
        "JOIN Vehicle v ON s.VIN = v.VIN "
        "JOIN Model   m ON v.model_id = m.model_id "
        "JOIN Brand   b ON m.brand_id = b.brand_id "
        "JOIN Customer c ON s.customer_id = c.customer_id "
        "WHERE s.sale_date >= DATE_SUB(CURDATE(), INTERVAL 3 YEAR) "
        "GROUP BY b.brand_name, yr, mon, wk, c.gender, income_range "
        "ORDER BY b.brand_name, yr, mon, wk";
    runMySQLQueryAndPrint(sql);
}

// Q2 - 결함 부품 추적: 입력한 공급업체가 해당 기간에 공급한 변속기 부품, 그 부품이 생산된 공장, 사용된 차량 VIN, 구매 고객까지 추적
void executeDefectivePartTrackingQuery() {
    cout << "\n=== Q2: Defective Part Tracking ===" << endl;
    string supplier = trim(readLine("  Supplier name (e.g. ZF Friedrichshafen): "));
    string from     = trim(readLine("  From date (YYYY-MM-DD): "));
    string to       = trim(readLine("  To   date (YYYY-MM-DD): "));

    if (supplier.empty() || !isValidDate(from) || !isValidDate(to)) {
        cout << "  Invalid input. Supplier must be non-empty and dates YYYY-MM-DD." << endl;
        return;
    }

    const char* sql =
        "SELECT p.part_id, p.part_name, p.manufacture_date, p.plant_name, "
        "       m.model_name, v.VIN, c.name AS customer, s.sale_date "
        "FROM Part p "
        "JOIN Supplier  su ON p.supplier_id = su.supplier_id "
        "JOIN Part_For  pf ON pf.part_id    = p.part_id "
        "JOIN Model     m  ON m.model_id    = pf.model_id "
        "JOIN Vehicle   v  ON v.model_id    = m.model_id "
        "JOIN Sale      s  ON s.VIN         = v.VIN "
        "JOIN Customer  c  ON c.customer_id = s.customer_id "
        "WHERE su.supplier_name = ? "
        "  AND p.part_type = 'transmission' "
        "  AND p.manufacture_date BETWEEN ? AND ? "
        "ORDER BY p.part_id, v.VIN";

    SQLHSTMT stmt = SQL_NULL_HSTMT;
    if (!SQL_SUCCEEDED(SQLAllocHandle(SQL_HANDLE_STMT, g_dbc, &stmt))) {
        odbcReportError(SQL_HANDLE_DBC, g_dbc, "alloc statement failed");
        return;
    }
    if (!SQL_SUCCEEDED(SQLPrepare(stmt, (SQLCHAR*)sql, SQL_NTS))) {
        odbcReportError(SQL_HANDLE_STMT, stmt, "SQLPrepare failed");
        SQLFreeHandle(SQL_HANDLE_STMT, stmt);
        return;
    }

    SQLLEN lenSupplier = SQL_NTS, lenFrom = SQL_NTS, lenTo = SQL_NTS;
    SQLBindParameter(stmt, 1, SQL_PARAM_INPUT, SQL_C_CHAR, SQL_VARCHAR, 100, 0,
                     (SQLPOINTER)supplier.c_str(), 0, &lenSupplier);
    SQLBindParameter(stmt, 2, SQL_PARAM_INPUT, SQL_C_CHAR, SQL_CHAR, 10, 0,
                     (SQLPOINTER)from.c_str(), 0, &lenFrom);
    SQLBindParameter(stmt, 3, SQL_PARAM_INPUT, SQL_C_CHAR, SQL_CHAR, 10, 0,
                     (SQLPOINTER)to.c_str(), 0, &lenTo);

    if (SQL_SUCCEEDED(SQLExecute(stmt)))
        printODBCResult(stmt);
    else
        odbcReportError(SQL_HANDLE_STMT, stmt, "SQLExecute failed");

    SQLFreeHandle(SQL_HANDLE_STMT, stmt);
}

// Q3 - 지난 1년 매출(금액) 상위 2개 브랜드
void executeTopBrandsByRevenueQuery() {
    cout << "\n=== Q3: Top 2 Brands by Revenue (past year) ===" << endl;
    const char* sql =
        "SELECT b.brand_name, "
        "       FORMAT(SUM(s.sale_price), 2) AS revenue, "
        "       COUNT(*) AS units "
        "FROM Sale s "
        "JOIN Vehicle v ON s.VIN = v.VIN "
        "JOIN Model   m ON v.model_id = m.model_id "
        "JOIN Brand   b ON m.brand_id = b.brand_id "
        "WHERE s.sale_date >= DATE_SUB(CURDATE(), INTERVAL 1 YEAR) "
        "GROUP BY b.brand_id, b.brand_name "
        "ORDER BY SUM(s.sale_price) DESC "
        "LIMIT 2";
    runMySQLQueryAndPrint(sql);
}

// Q4 - 지난 1년 판매 대수 상위 2개 브랜드
void executeTopBrandsByUnitSalesQuery() {
    cout << "\n=== Q4: Top 2 Brands by Unit Sales (past year) ===" << endl;
    const char* sql =
        "SELECT b.brand_name, "
        "       COUNT(*) AS units, "
        "       FORMAT(SUM(s.sale_price), 2) AS revenue "
        "FROM Sale s "
        "JOIN Vehicle v ON s.VIN = v.VIN "
        "JOIN Model   m ON v.model_id = m.model_id "
        "JOIN Brand   b ON m.brand_id = b.brand_id "
        "WHERE s.sale_date >= DATE_SUB(CURDATE(), INTERVAL 1 YEAR) "
        "GROUP BY b.brand_id, b.brand_name "
        "ORDER BY units DESC "
        "LIMIT 2";
    runMySQLQueryAndPrint(sql);
}

// Q5 - 특정 body_style이 가장 잘 팔리는 월
void executeSeasonalSalesQuery() {
    cout << "\n=== Q5: Seasonal Sales Pattern ===" << endl;
    string style = trim(readLine(
        "  Body style (sedan/SUV/convertible/truck/hatchback/coupe): "));
    if (style != "sedan" && style != "SUV" && style != "convertible" &&
        style != "truck" && style != "hatchback" && style != "coupe") {
        cout << "  Invalid body style." << endl;
        return;
    }

    const char* sql =
        "SELECT MONTH(s.sale_date) AS month_num, "
        "       MONTHNAME(s.sale_date) AS month_name, "
        "       COUNT(*) AS units "
        "FROM Sale s "
        "JOIN Vehicle v ON s.VIN = v.VIN "
        "JOIN Model   m ON v.model_id = m.model_id "
        "WHERE m.body_style = ? "
        "GROUP BY month_num, month_name "
        "ORDER BY units DESC, month_num";

    MYSQL_STMT* stmt = mysql_stmt_init(g_mysql);
    if (stmt == nullptr) {
        mysqlReportError("stmt_init failed");
        return;
    }
    if (mysql_stmt_prepare(stmt, sql, (unsigned long)strlen(sql)) != 0) {
        cerr << "[MySQL] prepare failed: " << mysql_stmt_error(stmt) << endl;
        mysql_stmt_close(stmt);
        return;
    }

    MYSQL_BIND pbind;
    memset(&pbind, 0, sizeof(pbind));
    char styleBuf[32];
    strncpy(styleBuf, style.c_str(), sizeof(styleBuf) - 1);
    styleBuf[sizeof(styleBuf) - 1] = '\0';
    unsigned long styleLen = (unsigned long)strlen(styleBuf);
    pbind.buffer_type   = MYSQL_TYPE_STRING;
    pbind.buffer        = styleBuf;
    pbind.buffer_length = sizeof(styleBuf);
    pbind.length        = &styleLen;
    if (mysql_stmt_bind_param(stmt, &pbind) != 0) {
        cerr << "[MySQL] bind_param failed: " << mysql_stmt_error(stmt) << endl;
        mysql_stmt_close(stmt);
        return;
    }
    if (mysql_stmt_execute(stmt) != 0) {
        cerr << "[MySQL] execute failed: " << mysql_stmt_error(stmt) << endl;
        mysql_stmt_close(stmt);
        return;
    }

    MYSQL_BIND rbind[3];
    memset(rbind, 0, sizeof(rbind));
    int           monthNum = 0;
    char          monthName[32];
    long long     units = 0;
    unsigned long nameLen = 0;
    bool          isNullName = false;

    rbind[0].buffer_type   = MYSQL_TYPE_LONG;
    rbind[0].buffer        = &monthNum;
    rbind[1].buffer_type   = MYSQL_TYPE_STRING;
    rbind[1].buffer        = monthName;
    rbind[1].buffer_length = sizeof(monthName);
    rbind[1].length        = &nameLen;
    rbind[1].is_null       = &isNullName;
    rbind[2].buffer_type   = MYSQL_TYPE_LONGLONG;
    rbind[2].buffer        = &units;

    if (mysql_stmt_bind_result(stmt, rbind) != 0) {
        cerr << "[MySQL] bind_result failed: " << mysql_stmt_error(stmt) << endl;
        mysql_stmt_close(stmt);
        return;
    }
    mysql_stmt_store_result(stmt);

    cout << "  month_num  month_name   units\n"
            "  ---------  -----------  -----" << endl;
    int rowCount = 0;
    while (mysql_stmt_fetch(stmt) == 0) {
        monthName[nameLen < sizeof(monthName) ? nameLen : sizeof(monthName) - 1] = '\0';
        cout << "  " << std::left  << std::setw(9)  << monthNum
             << "  "  << std::left  << std::setw(11) << monthName
             << "  "  << std::right << std::setw(5)  << units << endl;
        ++rowCount;
    }
    cout << "(" << rowCount << " row(s))" << endl;
    if (rowCount > 0)
        cout << "  -> 가장 많이 팔린 월이 맨 위에 표시됩니다." << endl;

    mysql_stmt_free_result(stmt);
    mysql_stmt_close(stmt);
}

// Q6 - 차량을 재고로 가장 오래 보유하는 딜러들 (입고일~판매일 평균)
void executeDealerInventoryQuery() {
    cout << "\n=== Q6: Dealer Inventory Efficiency (longest avg holding) ===" << endl;
    const char* sql =
        "SELECT d.dealer_id, d.dealer_name, "
        "       COUNT(*) AS vehicles_sold, "
        "       ROUND(AVG(DATEDIFF(s.sale_date, st.arrival_date)), 1) AS avg_days_in_stock "
        "FROM Stocks st "
        "JOIN Sale   s ON s.VIN = st.VIN AND s.dealer_id = st.dealer_id "
        "JOIN Dealer d ON d.dealer_id = st.dealer_id "
        "GROUP BY d.dealer_id, d.dealer_name "
        "ORDER BY avg_days_in_stock DESC";
    runODBCQueryAndPrint(sql);
}

// Q7 - 가장 많은 고유 모델에 부품을 공급하는 공급업체
void executeSupplierCoverageQuery() {
    cout << "\n=== Q7: Supplier Coverage (most distinct models) ===" << endl;
    const char* sql =
        "SELECT su.supplier_id, su.supplier_name, "
        "       COUNT(DISTINCT pf.model_id) AS distinct_models "
        "FROM Supplier su "
        "JOIN Part     p  ON p.supplier_id = su.supplier_id "
        "JOIN Part_For pf ON pf.part_id    = p.part_id "
        "GROUP BY su.supplier_id, su.supplier_name "
        "ORDER BY distinct_models DESC";
    runODBCQueryAndPrint(sql);
}

// 6. 메뉴 루프 =====================================================================
static void displayMenu() {
    cout << "\n=====================================================\n"
            "  Automobile Company Database - Query Menu\n"
            "=====================================================\n"
            "  1. Sales trends over the past 3 years        [MySQL C API]\n"
            "  2. Defective part tracking                   [ODBC]\n"
            "  3. Top 2 brands by revenue (past year)       [MySQL C API]\n"
            "  4. Top 2 brands by unit sales (past year)    [MySQL C API]\n"
            "  5. Seasonal sales pattern by body style      [MySQL C API]\n"
            "  6. Dealer inventory efficiency               [ODBC]\n"
            "  7. Supplier coverage                         [ODBC]\n"
            "  0. Exit\n"
            "=====================================================" << endl;
}

int main() {
    cout << "Connecting to the database..." << endl;
    bool mysqlOk = connectMySQL();
    bool odbcOk  = connectODBC();

    if (!mysqlOk || !odbcOk) {
        cerr << "\nOne or more connections failed. "
                "Check the credentials in database.h and that MySQL/the ODBC "
                "DSN are configured, then try again." << endl;
        disconnectAll();
        return 1;
    }

    bool running = true;
    while (running) {
        displayMenu();
        int choice = getUserChoice();
        switch (choice) {
            case 1: executeSalesTrendsQuery();           break;
            case 2: executeDefectivePartTrackingQuery(); break;
            case 3: executeTopBrandsByRevenueQuery();     break;
            case 4: executeTopBrandsByUnitSalesQuery();   break;
            case 5: executeSeasonalSalesQuery();          break;
            case 6: executeDealerInventoryQuery();        break;
            case 7: executeSupplierCoverageQuery();       break;
            case 0:
                running = false;
                cout << "\nClosing connections. Goodbye." << endl;
                break;
            default:
                cout << "  Invalid choice. Please enter a number from 0 to 7." << endl;
                break;
        }
    }

    disconnectAll();
    return 0;
}
