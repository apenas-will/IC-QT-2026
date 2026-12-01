OPENQASM 2.0;
include "qelib1.inc";
gate mcx q0,q1,q2,q3 { h q3; p(pi/8) q0; p(pi/8) q1; p(pi/8) q2; p(pi/8) q3; cx q0,q1; p(-pi/8) q1; cx q0,q1; cx q1,q2; p(-pi/8) q2; cx q0,q2; p(pi/8) q2; cx q1,q2; p(-pi/8) q2; cx q0,q2; cx q2,q3; p(-pi/8) q3; cx q1,q3; p(pi/8) q3; cx q2,q3; p(-pi/8) q3; cx q0,q3; p(pi/8) q3; cx q2,q3; p(-pi/8) q3; cx q1,q3; p(pi/8) q3; cx q2,q3; p(-pi/8) q3; cx q0,q3; h q3; }
gate mcx_g1 q0,q1,q2,q3,q4 { h q4; cp(pi/2) q3,q4; h q4; h q3; t q3; cx q2,q3; tdg q3; h q3; cx q0,q3; t q3; cx q1,q3; tdg q3; cx q0,q3; t q3; cx q1,q3; tdg q3; h q3; t q3; cx q2,q3; tdg q3; h q3; h q4; cp(-pi/2) q3,q4; h q4; h q3; t q3; cx q2,q3; tdg q3; h q3; t q3; cx q1,q3; tdg q3; cx q0,q3; t q3; cx q1,q3; tdg q3; cx q0,q3; h q3; t q3; cx q2,q3; tdg q3; h q3; h q4; cp(pi/8) q0,q4; h q4; cx q0,q1; h q4; cp(-pi/8) q1,q4; h q4; cx q0,q1; h q4; cp(pi/8) q1,q4; h q4; cx q1,q2; h q4; cp(-pi/8) q2,q4; h q4; cx q0,q2; h q4; cp(pi/8) q2,q4; h q4; cx q1,q2; h q4; cp(-pi/8) q2,q4; h q4; cx q0,q2; h q4; cp(pi/8) q2,q4; h q4; }
qreg q[7];
cx q[1],q[5];
cx q[2],q[1];
cx q[1],q[0];
ccx q[1],q[0],q[5];
cx q[0],q[5];
cx q[0],q[3];
cx q[0],q[4];
ccx q[3],q[4],q[5];
ccx q[3],q[4],q[0];
mcx q[0],q[1],q[2],q[6];
ccx q[1],q[2],q[5];
ccx q[0],q[2],q[6];
ccx q[3],q[4],q[0];
cx q[3],q[0];
u(0,0,pi/2) q[0];
u(pi/2,0,pi) q[0];
u(0,0,pi/4) q[0];
cx q[5],q[0];
u(0,0,-pi/4) q[0];
u(pi/2,0,pi) q[0];
u(0,0,-pi/2) q[0];
mcx_g1 q[0],q[1],q[3],q[4],q[6];
cx q[0],q[4];
