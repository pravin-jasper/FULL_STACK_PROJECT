import { Route, Routes } from "react-router-dom";
import Navbar from "./components/Navbar";
import Chatbot from "./components/chatbot/Chatbot";
import Home from "./pages/Home";
import Menu from "./pages/Menu";
import ProductDetail from "./pages/ProductDetail";
import { Login, Register } from "./pages/Auth";
import AdminProducts from "./pages/AdminProducts";
import ChatbotAdmin from "./pages/ChatbotAdmin";
import Favourites from "./pages/Favourites";
import MyOrders from "./pages/MyOrders";
import OrderDetails from "./pages/OrderDetails";
import PlaceOrder from "./pages/PlaceOrder";

export default function App() {
  return (
    <>
      <Navbar />
      <main className="container">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/menu" element={<Menu />} />
          <Route path="/category/:id" element={<Menu byCategory={true} />} />
          <Route path="/product/:id" element={<ProductDetail />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route path="/admin/products" element={<AdminProducts />} />
          <Route path="/admin/chatbot" element={<ChatbotAdmin />} />
          <Route path="/favourites" element={<Favourites />} />
          <Route path="/orders" element={<MyOrders />} />
          <Route path="/orders/:id" element={<OrderDetails />} />
          <Route path="/place-order" element={<PlaceOrder />} />
          <Route path="*" element={<p className="empty">Page not found.</p>} />
        </Routes>
      </main>
      <footer className="footer">© Online Food Shop — products are served live from the Django database.</footer>
      <Chatbot />
    </>
  );
}
