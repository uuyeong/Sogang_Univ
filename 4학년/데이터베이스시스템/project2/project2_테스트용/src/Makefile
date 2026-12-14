CXX      := g++
CXXFLAGS := -std=c++17 -Wall \
             -I/opt/homebrew/include \
             -I/opt/homebrew/Cellar/mysql-client/9.6.0/include/mysql

LDFLAGS  := -L/opt/homebrew/lib \
             -L/opt/homebrew/Cellar/mysql-client/9.6.0/lib \
             -lmysqlclient \
             -lodbc

TARGET   := db_app
SRC      := main.cpp

$(TARGET): $(SRC) database.h
	$(CXX) $(CXXFLAGS) -o $@ $(SRC) $(LDFLAGS)

clean:
	rm -f $(TARGET)
