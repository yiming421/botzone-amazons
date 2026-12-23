// Local one-shot adapter for sjj118/AlphaAmazons (public merged.cpp).
// The Linux runner uses a wall deadline, upstream uses clock() ticks.
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <ctime>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

static std::clock_t wall_ticks() {
    using namespace std::chrono;
    static const auto start = steady_clock::now();
    // Upstream dereferences the best arrow unconditionally. At most 4 * 27
    // queen moves can be expanded before its first arrow. Do not report a soft
    // timeout before that iteration. The external wall limit stays in force.
    static unsigned reads = 0;
    if (++reads <= 1 + 4 * 27 + 1) return 0;
    return duration_cast<duration<std::clock_t, std::ratio<1, CLOCKS_PER_SEC>>>(
        steady_clock::now() - start).count();
}

#define main upstream_entry
#define clock() wall_ticks()
#include "merged.cpp"
#undef clock
#undef main

int main() {
    std::srand(20000107);  // same seed as the upstream entry point
    int turn;
    if (!(std::cin >> turn) || turn < 1 || turn > 28) return 1;
    Bot bot;
    for (int i = 0; i < 2 * turn - 1; ++i) {
        Action action;
        if (!(std::cin >> action)) return 2;
        if (i == 0 && action.x0 == -1) continue;
        bot.doAction(action);
    }
    // Leave room for WSL scheduling and process setup/teardown. The upstream
    // getAction also reserves 1%, giving ~0.901 s of search on normal turns.
    const double seconds = (turn == 1 ? 2.0 : 1.0) - 0.090;
    std::cout << bot.getAction(seconds) << std::endl;
    // The process is disposable. Reclaim the entire search tree on exit instead
    // of recursively walking every node after the move has been flushed.
    std::_Exit(0);
}
