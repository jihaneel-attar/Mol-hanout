import { errorScreen, loadingScreen, notFoundScreen } from "./components.js";
import { route, start } from "./router.js";
import { addDebt, addPayment, customerDetail, debtsList, newCustomer } from "./screens/debts.js";
import { editPrice, productDetail, productsList, purchaseList, receive } from "./screens/goods.js";
import { home } from "./screens/home.js";

route("/", home);

route("/debts", debtsList);
route("/debts/new", newCustomer);
route("/debts/:id", customerDetail);
route("/debts/:id/add", addDebt);
route("/debts/:id/pay", addPayment);

route("/goods", productsList);
route("/goods/purchase-list", purchaseList);
route("/goods/receive", receive);
route("/goods/:id", productDetail);
route("/goods/:id/price", editPrice);

start(document.getElementById("app"), { error: errorScreen, notFound: notFoundScreen, loading: loadingScreen });
